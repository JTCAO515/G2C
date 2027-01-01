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
from datetime import datetime, timedelta, timezone
import json
import logging
import re
import threading
import unicodedata
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from . import lio_harness_tools
from .lio_hotel_search import TRIP_CITIES
from .lio_positive_trip import known_city_term
from .lio_harness import Ports, TurnRequest, handle_turn, harness_enabled, tools
from .lio_harness.intents import EDIT_TRIP, editable
from .lio_harness.switch import trip_edit_enabled
from .lio_harness_trip import edit_trip, edit_tool, write_reader
from .lio_harness_tools import TOO_MANY_LOOKUPS, ToolContext  # noqa: F401 (TOO_MANY_LOOKUPS: re-exported, tests read it here)
from .lio_harness.data import City, ModelTurn, ToolCall, ToolResult, Usage
from .lio_harness.switch import (
    answer_block_v2_enabled, currency_enabled, effort_enabled, empty_reask_enabled, f3_tools_enabled,
    kb_tools_enabled, transit_steps_enabled, v4_no_legacy_fallback_enabled,
)
from .lio_v4.answer_block_v2 import (
    AnswerBlockV2ValidationError,
    NeutralPlaceCandidate,
    build_answer_block_v2_batch,
    build_neutral_place_carousel_block,
    build_official_only_link_card_for_venue,
    build_place_card_block,
    build_place_object,
    build_prose_block,
    build_slot,
    build_tool_action_strip_block,
    build_verified_link_card_block,
    encode_answer_block_v2_effect,
    get_default_official_exclusive_guard,
    get_default_place_thumb_registry,
    place_ref_for_id,
    resolve_authorized_tools,
)
from .lio_v4_geo_resolver import get_geo_catalog, resolve_geo_intent
from .lio_harness.blocks import effect as blocks_effect, needs_blocks_effect
from .lio_harness.cards import effect as show_effect
from .lio_harness.context import redact_erased_earlier, text_mentions_target
from .lio_harness.gate import safety_gate
from .lio_harness.router import route_intent
from .lio_harness.turn import BUILT_IN_PROGRAMS

_UNUSABLE_FINISH = {'length': 'length', 'empty': 'stop', 'arguments': 'bad_arguments'}
_audit = logging.getLogger('cj_usage.audit')
CHINA = ZoneInfo('Asia/Shanghai')

# Leave non-weather city selection on the original place vocabulary.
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


# For weather, use only the bilingual names (not the hotel IDs) until #2735 supplies an explicit
# destination. Keep word boundaries between Latin names but accept Chinese immediately next to them.
_ALIASES = {alias: name for name, (english, _) in TRIP_CITIES.items()
            for alias in (english.lower(), english.lower().replace("'", ''))}
_CITY = re.compile('|'.join(map(re.escape, TRIP_CITIES)) + r"|(?<![a-z0-9])(?:"
                   + '|'.join(map(re.escape, _ALIASES)) + r")(?![a-z0-9])")


# Do not infer "no other city" from a miss in a finite list. Only a plain weather question can borrow
# the previous place. Unconsumed words (another destination, a comparison, a denial ...) block it.
_WEATHER = re.compile(r"天气|气温|下雨|下雪|下不下雨|降雨|带伞|冷不冷|热不热|暖和|冷吗|热吗|更冷|更热|下不下雪|刮风|几度|降温|要不要带伞|"
                      r"(?<![a-z])(?:weather|forecast|temperatures?|rain(?:y|s|ing)?|snow(?:y|s|ing)?|umbrella|cold|hot(?! pot)|warm|humid|windy)(?![a-z])")
_WEATHER_WORDS = re.compile(
    r"请问|帮我|查一下|看看|想知道|现在|我在|我|住在|这里|那里|那边|这边|当地|明天|今天|后天|今晚|明早|上午|下午|晚上|"
    r"上周|下周|周末|[一二三四五六七八九十0-9]{1,3}月|周[一二三四五六日天]|预报|怎么样|如何|多少|会不会|需要|要带什么衣服|还|"
    r"适合|带小孩|带老人|带孩子|逛公园|散步|出门|爬山|户外活动|[那再呢吗的会要去在市和了有看]|"
    r"(?<![a-z])(?:what's|what|is|how's|how|about|the|a|an|will|it|going|to|be|in|for|like|there|here|now|"
    r"this|next|weekend|week|morning|afternoon|evening|today|tomorrow|tonight|on|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"i'm|i|am|was|earlier|last|and|need|should|do|pack|please|check|bring|take|expect)(?![a-z])|[\s,.，。!！?？]")


def _weather_query(text):
    """Return (understood, lookup term). Only an understood question with no term may inherit a place."""
    found = list(_CITY.finditer(text))
    if len(found) > 1:
        return False, None
    match = found[0] if found else None
    # A street or a dish (南京路, Beijing duck) leaves words outside the weather vocabulary too.
    other = text[:match.start()] + ' ' + text[match.end():] if match else text
    if _WEATHER_WORDS.sub('', _WEATHER.sub(' ', other)):
        return False, None
    if match is None:
        return True, None
    return True, _lookup_term(match[0])


def _lookup_term(key):
    name = _ALIASES.get(key, key)
    if key != name and not known_city_term(key):
        # Outside the established canonical trip aliases, let the resolver see the pinyin
        # (Suzhou can mean 苏州 or 宿州). Conventional spellings like Harbin use the bilingual table.
        from .lio_city import forms
        if key in forms(name, 'city'):
            return TRIP_CITIES[name][0]
    return name


def _fold(text):
    return text.casefold().replace('’', "'").strip().rstrip('?？。.!！')


def _followup(text):
    return (text.endswith('呢') or text.startswith(('what about ', 'how about '))
            or text in ('明天', '后天', 'tomorrow', 'and tomorrow', 'and tonight', 'and today'))


# Share the same request forms between named cities and true local follow-ups.
# The city or local reference still occupies a single slot in the whole utterance.
_FIND_ZH = r'(?:推荐|找|查找)(?:一家|一个|一些)?'
_WHERE_ZH = r'(?:哪里|哪儿)'
_PLACE_ZH = (
    rf'(?:(?:的|有(?:什么|哪些|没有)?|{_WHERE_ZH}(?:有|能找到|可以找到)|{_FIND_ZH})?'
    r'(?:好吃的|餐厅|饭店|美食|(?:街头|街边)?小吃|咖啡店|好玩的|景点|博物馆|酒店|超市|地铁站)(?:推荐)?'
    rf'|{_WHERE_ZH}(?:能|可以)吃饭)(?:吗|呢)?')
_ASK_ZH = rf'(?:请问|请)?(?:帮我)?(?:{_FIND_ZH})?'
_PLACE_EN = (r'(?:(?:any|some|a|an) )?(?:(?:good|local) )?'
             r'(?:restaurants?|cafes?|hotels?|places to (?:eat|visit)|things to do|food|shops?|museums?)')
_FIND_EN = (r'(?:(?:can|could|would) you )?(?:please )?(?:help (?:me|us) )?'
            r'(?:find|recommend|suggest|show|search for|look for)(?: me| us)?')
_WHERE_EN = rf'(?:can|should) (?:i|we) (?:eat|dine|stay|find {_PLACE_EN})'
_ASK_EN = (
    rf'(?:(?:(?:are there|is there|what about|how about|{_FIND_EN}) )?{_PLACE_EN}'
    rf'|where {_WHERE_EN})')
_LOCAL = re.compile(
    rf'{_ASK_ZH}(?:那|这)?(?:附近|边上|周围|当地|那里|那儿|这边|那边){_PLACE_ZH}|'
    rf'{_ASK_EN} (?:nearby|around here|there|in (?:that|the same) city)')
_NAMED = re.compile(
    rf'{_ASK_ZH}在?@市?[，, ]?(?:附近|周围)?{_PLACE_ZH}|'
    rf'{_ASK_EN} (?:in|near|around) @|(?:in )?@,? {_ASK_EN}|where in @ {_WHERE_EN}')
_DIRECTIONS = re.compile(r'how (?:do i|can i|to) get to (.{1,64}) in @(?: by (?:metro|bus|taxi|subway))?')
_LOCATION = re.compile(
    r'(?:(?:我|我们)?(?:现在|上周)?在|(?:i am|we are|i was|we were|now) in )@'
    r'(?:市| now| last week)?')
# A future arrival can be recalled in this chat. It does not locate a current search.
_CONTEXT = re.compile(
    r'(?:i|we) (?:will )?(?:land|arrive) in @(?: on (?:mon|tues|wednes|thurs|fri|satur|sun)day)?|'
    r'tell me about @|how do i pay in @|will it be [a-z]+ in @')
_RECAP = re.compile(r'这(?:次|段|个)(?:对话|聊天)|刚才说|之前说|'
                    r'\b(?:our|this|the previous) (?:chat|conversation|discussion)\b')


def _prior_turns(run, state):
    # Only the masked traveler text of this stretch, never replies, summaries or originals behind a mask.
    # Don't reach across a gap left by erasure to find an older city.
    turns = [turn.text for turn in state.history if turn.role == 'traveler']
    seq = run.binding.message_sequence
    for prior, ref in zip(reversed(turns), reversed(run.refs[:len(turns)]), strict=True):
        seq -= 1
        if (ref['conversation_id'], ref['generation'], ref['sequence']) != (
                run.binding.conversation_id, run.binding.generation, seq):
            yield None
            return
        previous = _fold(prior)
        if previous in ('thanks', 'thank you', '谢谢', '好的', 'see you there'):
            continue
        yield previous


def _place_evidence(text):
    """One recognized name, with its role proven by the rest of the traveler's message."""
    mentions = list(_CITY.finditer(text))
    if len(mentions) != 1 or '@' in text:
        return None, None
    mention, = mentions
    if _ALIASES.get(mention[0], mention[0]) != city_term((text,)):
        return None, None
    shape = text[:mention.start()] + '@' + text[mention.end():]
    term = _lookup_term(mention[0])
    parts = re.split(r'[.!?。！？,，]\s*', shape, maxsplit=1)
    if len(parts) == 2 and _LOCATION.fullmatch(parts[0]) and _LOCAL.fullmatch(parts[1]):
        return term, 'place'
    if _NAMED.fullmatch(shape):
        return term, 'place'
    route = _DIRECTIONS.fullmatch(shape)
    if route:
        from .lio_practical_question import _named
        if _named(route[1]):
            return term, 'place'
    if _LOCATION.fullmatch(shape):
        return term, 'location'
    if _CONTEXT.fullmatch(parts[-1]):
        return term, 'context'
    return None, None


def _trip_plan_city(text):
    """Single unambiguous city mention in a trip_draft_plan / trip_compare_decide message (else None)."""
    folded = _fold(text)
    mentions = list(_CITY.finditer(folded))
    if len(mentions) != 1:
        return None
    mention, = mentions
    token = mention[0]
    canonical = _ALIASES.get(token, token)
    if writes_a_city_name(folded) and canonical != city_term((folded,)):
        return None
    is_zh = token in TRIP_CITIES
    rest = folded[mention.end():] if is_zh else folded[mention.end():].lstrip()
    followers = NOT_THE_CITY if is_zh else NOT_THE_CITY_WORDS
    keep = STILL_THE_CITY if is_zh else STILL_THE_CITY_WORDS
    if rest.startswith(followers) and not rest.startswith(keep):
        return None
    return _lookup_term(token)


def _validate_city_slot(value, label):
    if value is None:
        return None
    if isinstance(value, City):
        return City(value.name, value.adcode)
    if type(value) is str:
        return value
    raise ValueError(f'invalid {label}')


def _extract_source_pairs(raw_items):
    if not isinstance(raw_items, list):
        return None
    pairs = set()
    for item in raw_items:
        if type(item) is not dict:
            return None
        sid = item.get('source_id')
        sver = item.get('source_version')
        if type(sid) is not str or not sid or type(sver) is not int or sver < 1:
            return None
        pairs.add((sid, sver))
    return pairs


def _prose_aligned_with_memory_run(worker, run_memory, prose):
    """Verify @3 prose messages are valid and every source pair is authorized by worker.memory_run and run.memory."""
    from .lio_memory_prose import MemoryProse, memory_prose_sources, validate_memory_prose_message
    from cj_message.lio_plan_memory import MEMORY_PREFIX
    if not isinstance(prose, MemoryProse) or not prose.sources:
        return False
    captured = getattr(worker, 'memory_run', None)
    if captured is None or getattr(captured, 'epoch_only', False) or getattr(captured, 'memory_unavailable', False):
        return False
    if not run_memory:
        return False
    try:
        if prose.stable_message is None and prose.recent_message is None:
            return False
        emitted = set()
        for msg in (prose.stable_message, prose.recent_message):
            if msg is None:
                continue
            validate_memory_prose_message(msg)
            emitted.update(memory_prose_sources(msg))
        if not emitted or emitted != set(prose.sources):
            return False
        raw_payload = getattr(captured, 'payload', None)
        if not isinstance(raw_payload, (bytes, bytearray, str)):
            return False
        payload_doc = json.loads(raw_payload.decode('utf-8') if isinstance(raw_payload, (bytes, bytearray)) else raw_payload)
        if type(payload_doc) is not dict:
            return False
        payload_sources = _extract_source_pairs(payload_doc.get('items'))
        if not payload_sources:
            return False
        authorized_sources = set()
        for msg in run_memory:
            if type(msg) is not dict or msg.get('role') != 'user':
                return False
            content = msg.get('content')
            if type(content) is not str or not content.startswith(MEMORY_PREFIX):
                return False
            msg_doc = json.loads(content[len(MEMORY_PREFIX):])
            if type(msg_doc) is not dict:
                return False
            pairs = _extract_source_pairs(msg_doc.get('items'))
            if pairs is None:
                return False
            authorized_sources.update(pairs)
        if not authorized_sources:
            return False
        return emitted <= payload_sources and emitted <= authorized_sources
    except Exception:
        return False


def _place_destination(run, text, state, intent):
    """Only a named request or a complete local follow-up can supply the map's city."""
    folded = _fold(text)
    if intent == 'weather' or (intent == 'general' and _WEATHER.search(folded)):
        return None, False
    if _CITY.search(folded):
        term, role = _place_evidence(folded)
        return term, role == 'place'
    local = _LOCAL.fullmatch(folded)
    if not local and not _RECAP.search(folded):
        return None, False
    for previous in _prior_turns(run, state):
        if previous is None:
            return None, False
        if _LOCAL.fullmatch(previous):
            continue
        term, role = _place_evidence(previous)
        if local and role not in ('place', 'location'):
            return None, False
        return term, bool(local)
    return (state.city.name if not local and state.city is not None else None), False


def _weather_destination(run, text, state):
    folded = _fold(text)
    weather = _WEATHER.search(folded)
    if not weather and not _followup(folded):
        return None
    understood, term = _weather_query(folded)
    if not understood:
        return None
    if weather and term:
        return term

    for previous in _prior_turns(run, state):
        if previous is None:
            return None
        valid, place = _weather_query(previous)
        if not valid:
            return None
        if not weather:
            weather = _WEATHER.search(previous)
            if not weather and not _followup(previous):
                return None
        if term is None:
            term = place
        if weather and term:
            return term
    return state.city.name if weather and state.city is not None else None


class _Run:
    """One RUN as the new chain writes it: the worker's state after each event, and how many metered calls were begun."""

    def __init__(self, worker, binding, state):
        self.worker, self.binding, self.state, self.first = worker, binding, state, state
        self.model_calls = self.step_tools = self.begun = self.lookups = 0
        self.mismatched_place_sources = []  # Keep the evidence through verification and trace for this RUN.
        self.page_unreadable = False  # #3317: the official page failed once; this RUN does not ask for it again.
        self.place_refs = {}  # Only this RUN can resolve the labels returned by its place lookups.
        self.refs = ()  # the earlier originals whose text is in the model input: the Memory fence checks them
        self.memory = ()  # the Memory messages every answer model call of this RUN starts with (answer_memory)
        self.prose_active = False  # True only when handle_turn injects a verified MEMORY-RUN-CONSUME@3 message

    def event(self, kind, value=''):
        self.state = self.worker._event(self.binding, self.state, kind, value)


class WorkerModel:
    """ModelPort over the registered `model.tool_turn` operation."""

    def __init__(self, run, profile, *, trip_edit=False, tools_port=None):
        self.run, self.profile, self.trip_edit, self.tools_port = run, profile, trip_edit, tools_port

    def complete(self, request):
        from dataclasses import fields
        from cj_agent import provider
        from .real_services import ModelInput
        run = self.run
        # Only with the provider part of #2687 on main does ModelInput take an effort; only with the switch on is it sent.
        model_fields = {f.name for f in fields(ModelInput)}
        named = ({'effort': request.effort} if effort_enabled() and 'effort' in model_fields else {})
        # #2505: always pass explicit bool verdict (`True` only when harness no_think_admissible + CJ_LIO_NO_THINK=1
        # on attempt 0; `False` prevents legacy allowlist from overriding a harness rejection).
        no_think_opt = ({'no_think': bool(getattr(request, 'no_think', False))} if 'no_think' in model_fields else {})
        thinking_out = {}
        thinking_opt = ({'thinking_out': thinking_out} if 'thinking_out' in model_fields else {})
        model_override = getattr(request, 'model_id', None)
        model_opt = ({'model_override': model_override} if model_override is not None and 'model_override' in model_fields else {})
        filtered = getattr(provider, 'content_filtered', None)
        # First, as on the old chain, and before the fence below reads them. Added here and not in the harness context, so
        # every call of the turn has them and the turn's own trace never holds them.
        if run.model_calls and run.memory:
            # The previous answer does not authorize sending the same data again.
            from cj_message.lio_plan_memory import allowed
            if not allowed(run.worker, run.binding):
                from cj_run.core import Denied
                raise Denied('memory permission changed before follow-up')
        messages = [dict(message) for message in (request.messages if getattr(run, 'prose_active', False) else (*run.memory, *request.messages))]
        # As the old answer path does: the erasure fence gets the references of every earlier original it is sent.
        if run.refs:
            run.worker._model_history(run.binding, messages, request.system, message_refs=run.refs)
        else:
            run.worker._model_history(run.binding, messages, request.system)
        native_reply = {}
        # P2-3 (#3653 RT-32): consume the WorkerTools / exit-filtered `request.tools` rather than blindly
        # forwarding every enabled optional tool. Only code-owned definitions from `optional_definitions()`
        # may enter `harness_extra_tools` (forged/untrusted schemas in `request.tools` are never added).
        code_owned_extra = optional_definitions()
        budget_exit = getattr(getattr(run, 'worker', None), 'budget_exit', None)
        exit_supported_fn = getattr(budget_exit, 'supported_tool_names', None)
        if callable(exit_supported_fn):
            from .lio_harness.loop import LOCAL_EXEMPT_TOOL_NAMES
            exit_supported = frozenset(exit_supported_fn(local_only_names=LOCAL_EXEMPT_TOOL_NAMES))
        else:
            exit_supported = None
        req_tools = getattr(request, 'tools', None)
        if req_tools is None:
            requested_names = None
        elif req_tools:
            requested_names = frozenset(
                defn['function']['name']
                for defn in req_tools
                if isinstance(defn, dict)
                and isinstance(defn.get('function'), dict)
                and isinstance(defn['function'].get('name'), str)
            )
        elif exit_supported is not None or self.tools_port is not None or not getattr(request, 'allow_tools', True):
            # P2-3: When bound to a tools_port (all production harness turns), restricted exit, or final_answer step,
            # an explicitly empty `request.tools == ()` strictly keeps the tool list empty (no fallback to all tools).
            requested_names = frozenset()
        else:
            # Backward-compatibility path for legacy direct WorkerModel unit tests passing tools=().
            requested_names = None
        if requested_names is not None:
            extra = tuple(
                defn for defn in code_owned_extra
                if defn['function']['name'] in requested_names
                and (exit_supported is None or defn['function']['name'] in exit_supported)
            )
            allow_trip_edit = bool(
                self.trip_edit
                and EDIT_TRIP in requested_names
                and (exit_supported is None or EDIT_TRIP in exit_supported)
            )
            has_city_tool = any(
                name in requested_names and (exit_supported is None or name in exit_supported)
                for name in ('place_search', 'place_detail', 'place_route', 'weather')
            )
            confirmed_destination = has_city_tool
        else:
            extra = code_owned_extra
            allow_trip_edit = bool(self.trip_edit)
            confirmed_destination = True
        optional = {'harness_extra_tools': extra} if extra else {}
        key = 'model.tool_turn.' + str(run.model_calls)
        run.model_calls += 1
        run.begun += 1
        run.step_tools = 0
        chunks = run.worker._registered_stream(run.binding, key, 'model.tool_turn', ModelInput(
            messages, request.system, run.worker.provider, native_reply, final_answer=not request.allow_tools,
            turn_profile=self.profile, lio_answer=True, national=True, confirmed_destination=confirmed_destination,
            harness_place_labels=True, reask_settled=empty_reask_enabled(),
            **({'harness_trip_edit': True} if allow_trip_edit else {}), **optional, **named, **no_think_opt, **thinking_opt, **model_opt))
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
                # Unknown includes a failed receipt write, a failed settlement or an incomplete wire.
                # A parser tag on the exception cannot authorize another operation.
                raise
            # The supplier withheld the output for its content. The attempt stays unknown in the usage journal, as it
            # always did; the turn goes on to its fixed lead or the conservative answer (#2661).
            _audit.info('LIO_HARNESS_MODEL_FILTERED run_id=%s step=%d', run.binding.run_id, request.step)
            return ModelTurn(finish='content_filter', thinking_mode=thinking_out.get('mode'))
        counts = native_reply.get('usage') or {}
        # By name (#2814 review P2-U: by position the reasoning count landed in cache_miss_tokens). The misses are the
        # input the cache did not cover; unknown when the provider gave no cache count. Reasoning tokens are not kept.
        prompt, cached = counts.get('input_tokens') or 0, counts.get('cached_tokens')
        usage = Usage(prompt_tokens=prompt, completion_tokens=counts.get('output_tokens') or 0, cache_hit_tokens=cached,
                      cache_miss_tokens=None if cached is None else max(prompt - cached, 0))
        actual_mode = thinking_out.get('mode')
        # Exhausting the registered stream includes Meter.settle and the completion guard.
        # Never inspect this marker on the exception path, even if provider metadata exists.
        kind = native_reply.get('unusable')
        if kind is not None:
            _audit.info('LIO_HARNESS_MODEL_UNUSABLE run_id=%s step=%d kind=%s', run.binding.run_id, request.step, kind)
            return ModelTurn(finish=_UNUSABLE_FINISH[kind], usage=usage, thinking_mode=actual_mode)
        if not called:
            return ModelTurn(''.join(text), usage=usage, thinking_mode=actual_mode)
        assistant = native_reply['assistant']
        return ModelTurn(message=assistant, usage=usage, thinking_mode=actual_mode, tool_calls=tuple(
            ToolCall(call['id'], call['function']['name'], call['function']['arguments']) for call in assistant['tool_calls']))


def optional_definitions():
    """The optional tools whose switch is on, in the order they follow the fixed list: convert_currency, the F3 tools,
    transit_route, then the 3 zero-network local KB tools. The one place that says so: `WorkerTools.definitions` (the
    list the context and its prefix key are made from) and `WorkerModel.complete` (the list the supplier is sent,
    #3427) both read it, so the model is offered what the context says it was offered."""
    return ((tools.OPTIONAL_TOOLS if currency_enabled() else ()) + (tools.F3_TOOLS if f3_tools_enabled() else ())
            + (tools.TRANSIT_TOOLS if transit_steps_enabled() else ())
            + (tools.KB_TOOLS if kb_tools_enabled() else ()))


class WorkerTools:
    """ToolPort over the registered tool operations: the tools and their checks are lio_harness.tools, the run is
    lio_harness_tools."""

    def __init__(self, run, city, chinese, *, city_tools=tools.NAMES, edit=None, dual_form=True, locale=None):
        self.run, self.city, self.chinese = run, city, chinese
        self.city_tools = city_tools
        self.edit = edit  # (call, request, state) -> ToolResult on a trip_edit turn (#2644), None on every other
        self.dual_form = bool(dual_form)
        self.locale = locale

    def supported_tool_names(self):
        """Return the active exit's supported tool names (plus local-only tools), or None when unrestricted."""
        budget_exit = getattr(getattr(self.run, 'worker', None), 'budget_exit', None)
        exit_fn = getattr(budget_exit, 'supported_tool_names', None)
        if not callable(exit_fn):
            return None
        from .lio_harness.loop import LOCAL_EXEMPT_TOOL_NAMES
        return frozenset(exit_fn(local_only_names=LOCAL_EXEMPT_TOOL_NAMES))

    def definitions(self):
        # The optional tools (convert_currency, #2735 F3-c) follow the fixed list only while their switch is on; off,
        # the list is exactly TOOLS, as before. When bound to a capability-restricted exit (e.g. Native4), intersect
        # against its supported tool names so Section 2 context and ModelRequest.tools stay aligned (WP-06 P2-3).
        extra = () if self.edit is None else (edit_tool(),)
        all_defs = tools.TOOLS + optional_definitions() + extra
        supported = self.supported_tool_names()
        if supported is None:
            return all_defs
        return tuple(
            defn for defn in all_defs
            if isinstance(defn, dict) and isinstance(defn.get('function'), dict)
            and defn['function'].get('name') in supported
        )

    def _context(self, name, request=None, state=None):
        # The same binding for deduplication, first dispatch and retries, including general intent.
        # Neither an unrelated tool nor the model's city code grants a map destination.
        city = self.city if name in self.city_tools else None
        return ToolContext(self.run, city=city, chinese=self.chinese, request=request, state=state, locale=self.locale)

    def query(self, call):
        """What the call asks once normalised as `lio_harness_tools.call` runs it (#2814 review R-4): two calls that
        differ only in how the model wrote the same lookup are one lookup, metered once. A call that cannot be
        normalised is just itself (`call` answers it)."""
        from .lio_harness.loop import query_of
        try:
            parsed = tools.parse(call)
        except KeyError:   # a name the tools do not have: the loop answers it
            return query_of(call)
        if isinstance(parsed, ToolResult):
            return query_of(call)
        normalised = lio_harness_tools.query(call.name, parsed, self._context(call.name))
        return query_of(call) if normalised is None else normalised

    def call(self, call, request, state):
        if call.name == EDIT_TRIP and self.edit is not None:
            return self.edit(call, request, state)
        parsed = tools.parse(call)
        if isinstance(parsed, ToolResult):
            return parsed
        return lio_harness_tools.call(call.name, parsed, self._context(call.name, request, state),
                                      dual_form=self.dual_form)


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
    from .lio_harness_trip import hooks
    from .lio_state import HarnessState
    with _STATES_LOCK:
        held = _STATES.get((id(database), id(mask)))
        if held is None or held[0] is not database or held[1] is not mask:
            held = _STATES[id(database), id(mask)] = (database, mask, _new_state(database, mask, HarnessState, hooks))
            while len(_STATES) > _STATES_KEPT:
                _STATES.popitem(last=False)
        return held[2]


def _new_state(database, mask, state, hooks):
    snapshot, changes = hooks(database, mask)
    return state(database, masker=memory_masker, id_mask=mask, trip_snapshot=snapshot, trip_changes=changes,
                 write_reader=write_reader(database))


def memory_masker(database, scope, turns):
    """HarnessState's `masker` over the R line's rules (cj_api.lio_memory_mask, #2643): the earlier turns as the models
    may see them, or None when the switch is off or the mask cannot be decided (HarnessState then sends all or nothing).

    Read the timeline once, including the records of conversations outside the window. Past MAX_SCAN the
    reader checks each conversation separately and marks the result so HarnessState cannot certify cross-chat
    context. A stop committed during the read invalidates the whole timeline."""
    from cj_memory.given import mask_enabled
    if not mask_enabled():
        return None
    from .lio_memory_mask import PLACEHOLDER, log, read_mask, still_current
    loading = _LOADING.get()
    if loading is None:
        return None   # not called from this module's load: no binding and no placeholder language, so nothing is decided
    current, locale = loading
    from .lio_state import WithinConversation
    if current.scope != scope:
        raise ValueError('timeline scope mismatch')
    if not turns:
        return ()
    refs = [dict(conversation_id=t.conversation_id, generation=t.generation, sequence=t.sequence,
                 message_id=t.message_id, input_sha256=t.input_sha256) for t in turns]
    mask = read_mask(database, current, refs, timeline=True)
    if mask is None:
        return None
    if not still_current(database, current, mask):
        _audit.info('LIO_MEMORY_MASK_STALE run_id=%s', current.run_id)
        return None
    placeholder = PLACEHOLDER['zh' if locale == 'zh' else 'en']
    kept = []
    for turn in turns:
        if turn.message_id in mask.dropped:
            continue
        if turn.message_id in mask.masked:
            turn = replace(turn, text=placeholder, reply=None)
        elif turn.message_id in mask.withheld:
            turn = replace(turn, reply=None)
        kept.append(turn)
    log(current, mask, sum(t.reply is not None for t in kept))
    return WithinConversation(kept) if mask.within_conversation else tuple(kept)


def memory_intent(request, state):
    """Ports.memory_intent over the R line's recogniser (cj_message.lio_memory_commands.classify, #2660): 'memory_query'
    for "what do you remember about me", 'memory_command' for remember / change / forget / pause / resume, None for
    anything else. None of the #2698 review's "same words, another need" is one ("忘记带护照了怎么办", "删掉这条行程",
    "记住我是美国护照，去上海需要签证吗"), so it is asked as it is, whatever CJ_LIO_MEMORY_COMMANDS says. One kind is
    wider than a whole sentence: a change of a memory followed by a question ("修改我的偏好，顺便推荐个餐厅", "set my
    budget to 500, how do I pay with WeChat") is 'memory_command' as well (#3072 review P2-1). Kept so: the worker's
    program takes the same message as a command when CJ_LIO_MEMORY_COMMANDS is on, and a message that asks to change a
    memory is not one for the new chain's model, which could answer "changed".
    The new chain has no program for either row yet: such a turn goes back to the old chain before any metered call (the
    worker answers it there, by program when CJ_LIO_MEMORY_COMMANDS is on), and the new chain's model never answers
    "remember this" as an ordinary message, saying it saved what it did not.
    `request.text` is the message after HarnessDispatch's `mask`; the worker classifies the message before it. The
    opt-in identifier mask must leave the instructions themselves intact (#3072 review P3-1)."""
    from cj_message.lio_memory_commands import classify
    command = classify(request.text, request.locale or 'zh')
    if command is None:
        return None
    return 'memory_query' if command.kind == 'list' else 'memory_command'


def _editable_on_turn_gate(request, state, gate):
    """intents.editable on the gate handle_turn routes with (#3353 review, P1): with CJ_LIO_HARNESS_SAFETY_PROFILE on, a
    constraint the traveler stated earlier adds its key there. Offered edit_trip on the narrower gate, the turn would go
    back to the old chain inside handle_turn, after this host had begun it; so the host asks on the same gate."""
    from .lio_harness.switch import safety_profile_enabled
    if safety_profile_enabled():
        from .lio_harness.safety_profile import for_turn
        profile = for_turn(request, state)
        gate = safety_gate(request, replace(state, safety_profile=profile), profile)
    return editable(request, state, gate)


def answer_memory(worker, binding, text):
    """`(messages, key)`: the Memory messages this RUN's answer models are given, and what they are told about them
    (#2647). The messages are the old chain's own (`Worker._memory_messages`: the same capture, consent and
    health/religion guard), byte for byte, because erasure cleanup recognises a registered model input that used an
    item only by that message (cj_cleanup.memory_inputs.consumes_sources). The key is one of context.MEMORY_LINES, or ''
    for a worker with no Memory. 'empty' only when nothing is left for the model and nothing says items may exist."""
    captured = getattr(worker, 'memory_run', None)
    if captured is None:
        return (), ''
    from cj_agent.worker import _NEVER_SWALLOWED
    from cj_message.lio_plan_memory import _count, _is_memory
    try:
        from cj_message.lio_plan_memory import allowed, guard_enabled, status_enabled
        # Without a guard there is no authorization decision attached to the returned list.
        if not guard_enabled() and not allowed(worker, binding):
            return (), 'withheld'
        messages = worker._memory_messages(binding, text, answer=True)
        status = worker.lio_memory_status
        if status == 'not_granted':
            return (), 'not_granted'
        if status == 'empty':
            return (), 'empty'
        if status == 'unavailable' or (status is None and guard_enabled() and
                                       (status_enabled() or not allowed(worker, binding))):
            return (), 'withheld'
        # RuntimeRun.messages always puts the traveler's own instruction last.
        given = tuple(message for message in messages[:-1] if _is_memory(message))
    except _NEVER_SWALLOWED:
        raise
    except Exception as error:
        # The turn stays here: it may carry reviewed safety lines, which the old chain gives only under another switch.
        _audit.info('LIO_HARNESS_MEMORY_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return (), 'withheld'
    if _count(given):
        return given, 'given'
    given = ()  # a message with no item in it says nothing the task note does not, so none is sent
    if status is None and getattr(captured, 'memory_unavailable', False) is False:
        try:
            items = json.loads(captured.payload.decode('utf-8'))['items']
        except Exception:
            items = None
        if items == []:
            return given, 'empty'
    return given, 'withheld'


def memory_filtered(worker, text, given):
    """Whether saved items exist that the answer models were not given: more items on file than in what they are given
    (#3326 review P2-1). The count is the whole canonical snapshot of the RUN (every slot, also those the prompt does not
    select, and what the byte budget dropped) and the RUN's own Memory messages; the larger one counts. Anything that cannot
    be counted is taken as filtered: the allergy card must not be made on a guess about what the traveler has saved."""
    captured = getattr(worker, 'memory_run', None)
    if captured is None:
        return False
    # A RUN that only fenced (a sign-in pool account while its Memory is off, or a store that could not be read) read no
    # item at all: its snapshot is empty whatever is on file, so nothing it says proves there is none.
    if getattr(captured, 'epoch_only', False) or getattr(captured, 'memory_unavailable', False):
        return True
    from cj_message.lio_plan_memory import _count
    try:
        kept = _count(given)
        on_file = max(_count(captured.messages(text)), len(captured.snapshot.items))
        return on_file > kept
    except Exception:
        return True


class _Loaded:
    """handle_turn's StatePort for one turn: the state was read once, before the city was confirmed."""

    def __init__(self, state, inner):
        self.state, self.inner = state, inner

    def load(self, request):
        return self.state

    def commit(self, request, result):
        self.inner.commit(request, result)


def slim_trace(trace, *, include_placeholder=False):
    """The turn trace as the trace store gets it (#2646; WP-06 P2-2 / RT-13).

    Delegates directly to `lio_harness.trace_redaction.slim_trace` so every `private=True` section
    has its plaintext 100% stripped across all host storage paths alongside slimmed call records.
    """
    from .lio_harness.trace_redaction import slim_trace as _redact_slim_trace
    return _redact_slim_trace(trace, include_placeholder=include_placeholder)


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


def _effective_locale(text, stored_locale):
    """Resolve the turn locale across 7 scripts when CJ_I18N_7LANG is on; unchanged when off."""
    from .i18n_locales import i18n_7lang_enabled
    if not i18n_7lang_enabled():
        return stored_locale
    from cj_message.lio_locale_detect import detect_locale
    return detect_locale(text, preferred_language=stored_locale)


_ENTITY_REFS_KEPT = 256
# R-0 honest zero-echo notes when no durable in-chat deletion backend committed (lio_memory_commands.py:326,440).
_HONEST_MIXED_ERASURE_NOTE = {
    'zh': '本轮对话已跳过相关内容且不会存入记忆；如需停用或删除已保存的记忆，请在「记忆」页操作。',
    'en': "I won't save that from this turn and left it out of this reply; to stop or delete saved memories, please use the Memory page.",
}
_OMITTED_HISTORY_PLACEHOLDER = {
    'zh': '（本轮已跳过相关内容）',
    'en': '[omitted from this turn]',
}


def _text_mentions_target(text, targets):
    """Conservative boundary match (shared with context.text_mentions_target)."""
    return text_mentions_target(text, targets)


def _redact_erased_history(history, targets, locale):
    if not history or not targets:
        return history
    placeholder = _OMITTED_HISTORY_PLACEHOLDER['zh' if locale == 'zh' else 'en']
    changed = False
    out = []
    for turn in history:
        if _text_mentions_target(getattr(turn, 'text', None), targets):
            out.append(replace(turn, text=placeholder))
            changed = True
        else:
            out.append(turn)
    return tuple(out) if changed else history


_V4_FAIL_CLOSED_FALLBACK_TEXT = {
    'zh': '当前规划服务暂时不可用，已暂停新建规划（不会回退旧规划链）；查阅现有行程、紧急求助、回执查询与隐私擦除功能仍可正常使用，请稍后再试。',
    'en': 'Planning is temporarily unavailable and new planning is paused fail-closed (no legacy fallback). Viewing trips, emergency help, receipts, and privacy erasure remain available; please try again shortly.',
}

_HARNESS_AB2_NAMESPACE = UUID('4a1b2c3d-5e6f-4789-9abc-def012345678')
_AB2_RAW_URL_RE = re.compile(r'(?:[a-zA-Z][a-zA-Z0-9+.\-]*://\S+|[mM][aA][iI][lL][tT][oO]:\S+|[tT][eE][lL]:\S+)')
_AB2_BARE_SCHEME_RE = re.compile(r'[a-zA-Z][a-zA-Z0-9+.\-]*://')
_AB2_RESIDUAL_CONTACT_SCHEME_RE = re.compile(r'(?i)(mailto|tel):')
_AB2_INLINE_TOOL_MAP = {
    'scan_tag': 'scan',
    'save_to_cards': 'show-cards',
    'face_to_face': 'face-to-face',
    'preview_itinerary': 'roadbook',
    'get_a_ride': 'taxi',
    'compare_prices': 'currency',
}


def _ws2_city_term(geo_res, text, intent_key):
    """Extract a canonical Chinese city lookup term from WS-2 `resolve_geo_intent()` when legacy regexes miss.

    Respects R-2 (#2657) strict city-binding:
    - Planning turns (`trip_compare_decide`, `trip_draft_plan`) resolve any of 300+ nationwide cities,
      sub-city anchors, and multi-leg plans (e.g. `规划广佛三日游`, `帮我规划潮州三日游`).
    - Non-planning, non-weather turns resolve unambiguous single-city sub-anchors (e.g. `顺德`, `阳朔`)
      without breaking ambiguous two-city or unsupported-city weather/place guards.
    """
    if geo_res is None or geo_res.state not in ('resolved_single', 'resolved_multi_leg'):
        return None
    if not geo_res.ordered_parent_keys:
        return None
    folded = _fold(text)
    # Preserve street/dish exclusions (e.g. 南京路, Beijing duck, 苏州河) against false city confirmation.
    if writes_a_city_name(folded) and city_term((folded,)) is None:
        return None
    is_planning = intent_key in ('trip_compare_decide', 'trip_draft_plan')
    is_single_anchor = (
        geo_res.state == 'resolved_single'
        and bool(geo_res.anchors)
        and intent_key != 'weather'
    )
    if not (is_planning or is_single_anchor):
        return None
    primary_key = geo_res.ordered_parent_keys[0]
    cities = get_geo_catalog().get('cities') or {}
    city_meta = cities.get(primary_key) if isinstance(cities, dict) else None
    if isinstance(city_meta, dict):
        names = city_meta.get('names') or {}
        zh_name = names.get('zh') if isinstance(names, dict) else None
        if isinstance(zh_name, str) and zh_name.strip():
            return zh_name.strip()
    return None


def _sanitize_ab2_text(text):
    """Sanitize reply prose for closed `AnswerBlock.v2` `runs` (zero raw URLs, zero control/BiDi/`<>`)."""
    cleaned = _AB2_RAW_URL_RE.sub('', str(text or ''))
    out_chars = []
    for ch in cleaned:
        cp = ord(ch)
        if ch in '\r\n\t':
            out_chars.append(' ')
        elif cp <= 0x1F or cp == 0x7F or (0x202A <= cp <= 0x202E) or (0x2066 <= cp <= 0x2069):
            continue
        elif ch == '<':
            out_chars.append('(')
        elif ch == '>':
            out_chars.append(')')
        elif unicodedata.category(ch) in ('Cc', 'Cf'):
            continue
        else:
            out_chars.append(ch)
    result = ' '.join(''.join(out_chars).split()).strip()
    # Residual guard: neutralize bare `scheme://` and `tel:`/`mailto:` suffixes (e.g. "Hotel: ..." / "Tel: ...")
    # so sanitized prose is guaranteed to pass AnswerBlock.v2's strict RAW_URL_RE check.
    result = _AB2_BARE_SCHEME_RE.sub('', result)
    result = _AB2_RESIDUAL_CONTACT_SCHEME_RE.sub(r'\1 -', result)
    return ' '.join(result.split()).strip()


def _ab2_localized_city_label(city_slug_or_key, *, locale):
    from .lio_v4_geo import CITY_META_BY_KEY, CITY_META_BY_SLUG, normalize_locale as _norm_geo_loc
    lang = _norm_geo_loc(locale)
    raw = str(city_slug_or_key or '').strip()
    if raw:
        meta = CITY_META_BY_KEY.get(raw) or CITY_META_BY_SLUG.get(raw.lower())
        if meta is not None:
            localized = meta.names.get(lang) or meta.names.get('en') or meta.names.get('zh')
            if isinstance(localized, str) and localized.strip():
                return localized.strip()
        return raw
    return '中国' if lang == 'zh' else 'China'


def _ab2_kb_source_label(blk, *, locale):
    is_zh = str(locale or '').lower().startswith('zh')
    base = _sanitize_ab2_text(getattr(blk, 'title', '') or '')
    if not base:
        return ''
    tier = str(getattr(blk, 'source_tier', '') or 'S1').upper()
    checked = _sanitize_ab2_text(getattr(blk, 'checked_on', '') or '')
    dual = bool(getattr(blk, 'dual_verified', False))
    badge = (
        ('双源核验' if is_zh else 'Dual-Verified')
        if dual else tier
    )
    suffix = f' · {badge} ({checked})' if checked else f' · {badge}'
    max_base = max(12, 96 - len(suffix))
    return f'{base[:max_base].rstrip()}{suffix}'[:96]


def _place_has_verified_coordinates(place_id, ref_entry=None):
    """Return True iff `place_id` has verified GCJ-02 coordinates (`cj_places.coord_status == 'verified'`)
    or a live verified GCJ-02 coordinate from `ref_entry` (RT-16).

    Wikidata `wgs84`-only entries have `coord_status == 'unverified'` and `lat/lng=null` in
    `LioPlaces.v1.json`, so they MUST NOT emit `navigate`.
    """
    import math

    def _valid_point(pt):
        if not isinstance(pt, dict):
            return False
        lat = pt.get('lat')
        lng = pt.get('lng')
        if type(lat) not in (int, float) or type(lng) not in (int, float):
            return False
        if isinstance(lat, bool) or isinstance(lng, bool):
            return False
        if not (math.isfinite(lat) and math.isfinite(lng)):
            return False
        return 18.0 <= float(lat) <= 54.0 and 73.0 <= float(lng) <= 135.5

    try:
        from cj_fact import places as cj_places
        from .kb_harness_bridge import resolve_place_by_id
        raw_place = resolve_place_by_id(place_id)
    except Exception:
        cj_places = None
        raw_place = None
    if isinstance(raw_place, dict) and cj_places is not None:
        if cj_places.coord_status(raw_place) == 'verified':
            loc = raw_place.get('location')
            if isinstance(loc, dict) and _valid_point(loc.get('gcj02')):
                return True
    if isinstance(ref_entry, dict):
        coord = ref_entry.get('coordinate')
        val = coord.get('value') if isinstance(coord, dict) else None
        if isinstance(val, dict):
            if _valid_point(val):
                return True
            raw_str = val.get('raw')
            if isinstance(raw_str, str) and ',' in raw_str:
                parts = raw_str.split(',', 1)
                try:
                    lng_f, lat_f = float(parts[0].strip()), float(parts[1].strip())
                    if math.isfinite(lat_f) and math.isfinite(lng_f) and 18.0 <= lat_f <= 54.0 and 73.0 <= lng_f <= 135.5:
                        return True
                except ValueError:
                    pass
    return False


_AB2_RESERVED_TEST_HOSTS: frozenset[str] = frozenset((
    'localhost', 'example.com', 'example.org', 'example.net',
))
_AB2_RESERVED_TEST_TLDS: tuple[str, ...] = (
    '.localhost', '.local', '.internal', '.invalid', '.example', '.test',
    '.example.com', '.example.org', '.example.net',
)
_AB2_COMMUNITY_S3_HOSTS: tuple[str, ...] = (
    'reddit.com', 'redd.it', 'xiaohongshu.com', 'xhslink.com', 'zhihu.com',
    'dianping.com', 'mafengwo.cn', 'mafengwo.com', 'tripadvisor.com', 'tripadvisor.cn',
    'douyin.com', 'tiktok.com', 'instagram.com', 'facebook.com', 'twitter.com', 'x.com',
    'youtube.com', 'youtu.be', 'weibo.com', 'douban.com', 'tieba.baidu.com', 'quora.com',
    'medium.com', 'qyer.com',
)


def _validate_public_official_https_url(raw_url):
    """Return normalized public official HTTPS URL, or None for malformed/private/reserved/S3 URLs (RT-15)."""
    import ipaddress
    from urllib.parse import urlparse

    if not isinstance(raw_url, str):
        return None
    norm_url = raw_url.strip()
    if not norm_url or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in norm_url):
        return None
    try:
        parsed = urlparse(norm_url)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() != 'https':
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    host = (parsed.hostname or '').strip().lower().rstrip('.')
    if not host or '.' not in host:
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    if host in _AB2_RESERVED_TEST_HOSTS or any(host.endswith(suffix) for suffix in _AB2_RESERVED_TEST_TLDS):
        return None
    if any(host == dom or host.endswith('.' + dom) for dom in _AB2_COMMUNITY_S3_HOSTS):
        return None
    return norm_url


def _extract_ab2_allowed_cities(*, geo_resolution=None, grounding_bundle=None):
    """Extract canonical turn city slugs from `grounding_bundle.turn_cities` and/or `geo_resolution` (RT-03)."""
    cities = []
    if grounding_bundle is not None:
        for c in getattr(grounding_bundle, 'turn_cities', ()) or ():
            if isinstance(c, str) and c.strip():
                norm = 'hongkong' if c.strip().lower() in ('hong_kong', 'hongkong') else c.strip().lower()
                if norm not in cities:
                    cities.append(norm)
    if not cities and geo_resolution is not None:
        for anchor in getattr(geo_resolution, 'anchors', ()) or ():
            slug = getattr(anchor, 'city_slug', None) or getattr(anchor, 'slug', None)
            if isinstance(slug, str) and slug.strip():
                norm = 'hongkong' if slug.strip().lower() in ('hong_kong', 'hongkong') else slug.strip().lower()
                if norm not in cities:
                    cities.append(norm)
    return tuple(cities)


def _build_harness_answer_block_v2(*, binding, final_text, sources, cards, reply_blocks, place_refs,
                                   geo_resolution, locale, now_utc=None, grounding_bundle=None,
                                   authorized_citations_out=None):
    """Construct and strictly validate a closed `AnswerBlock.v2` batch for a finished harness turn.

    When `authorized_citations_out` is a list, appends one `LioCitation(key=target_ref, ...)` per
    emitted `verified_link_card(scope='source')` so 100% of source cards resolve deterministically
    in the same turn by exact `target_ref` (RT-15).
    """
    from cj_message.lio_context import LioCitation

    eval_now = now_utc if now_utc is not None else datetime.now(timezone.utc)
    expires_iso = (eval_now + timedelta(hours=24)).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    seed = f'{binding.scope}:{binding.run_id}:{binding.message_id}'
    batch_id = str(uuid5(_HARNESS_AB2_NAMESPACE, f'batch:{seed}'))
    view_ref = str(uuid5(_HARNESS_AB2_NAMESPACE, f'view:{seed}'))
    projection_id = str(uuid5(_HARNESS_AB2_NAMESPACE, f'projection:{seed}'))
    authority_ref = str(uuid5(_HARNESS_AB2_NAMESPACE, f'authority:{seed}'))
    list_id = str(uuid5(_HARNESS_AB2_NAMESPACE, f'list:{seed}'))
    policy_ref = str(uuid5(_HARNESS_AB2_NAMESPACE, 'policy:g2c-answer-block-v2'))
    allowed_cities = _extract_ab2_allowed_cities(geo_resolution=geo_resolution, grounding_bundle=grounding_bundle)

    safe_text = _sanitize_ab2_text(final_text)
    if not safe_text:
        return None

    blocks = []
    # 1. Verified prose block (chunked to <=768 chars per run, <=48 runs).
    runs = []
    step = 700
    for pos in range(0, min(len(safe_text), step * 48), step):
        chunk = safe_text[pos:pos + step].strip()
        if chunk:
            runs.append({'type': 'text', 'text': chunk})
    if not runs:
        return None
    blocks.append(build_prose_block(
        block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'prose:{seed}')),
        runs=runs,
    ))

    # 2. Place cards / carousel (no `asset is None: continue` drop; no hard single-card `break`).
    # Emits 1 `place_card` or 2–3-place `place_carousel` with bundled PlaceThumbs when available
    # and graceful `media: []` fallback; emits `navigate` ONLY for places with verified coordinates (RT-16).
    thumb_registry = get_default_place_thumb_registry()
    official_guard = get_default_official_exclusive_guard()
    geo_registry = None
    place_ids = []
    seen_pids = set()
    ref_by_pid = {}
    for blk in reply_blocks or ():
        pid = getattr(blk, 'primary_id', None)
        if isinstance(pid, str) and pid.startswith('pl_') and pid not in seen_pids:
            seen_pids.add(pid)
            place_ids.append(pid)
        for ref in getattr(blk, 'entity_refs', None) or ():
            rpid = ref.get('place_id') if isinstance(ref, dict) else None
            if isinstance(rpid, str) and rpid.startswith('pl_') and rpid not in seen_pids:
                seen_pids.add(rpid)
                place_ids.append(rpid)
    for place in (place_refs or {}).values():
        if isinstance(place, dict):
            pid = place.get('place_id') or place.get('canonical_id')
            if isinstance(pid, str) and pid.startswith('pl_'):
                ref_by_pid.setdefault(pid, place)
                if pid not in seen_pids:
                    seen_pids.add(pid)
                    place_ids.append(pid)
    if grounding_bundle is not None:
        for pid in getattr(grounding_bundle, 'place_ids', ()) or ():
            if isinstance(pid, str) and pid.startswith('pl_') and pid not in seen_pids:
                seen_pids.add(pid)
                place_ids.append(pid)

    is_zh = str(locale or '').lower().startswith('zh')
    resolved_places = []
    for pid in place_ids:
        if len(resolved_places) >= 3:
            break
        asset = thumb_registry.by_place_id(pid)
        if asset is not None:
            raw_name = asset.name_zh if is_zh else (asset.name_en or asset.name_zh)
            raw_area = _ab2_localized_city_label(asset.city, locale=locale)
        else:
            if geo_registry is None:
                try:
                    from .kb_harness_bridge import get_geo_registry
                    geo_registry = get_geo_registry()
                except Exception:
                    geo_registry = False
            reg_entity = geo_registry.get(pid) if geo_registry else None
            if reg_entity is not None:
                raw_name = reg_entity.localized_name(locale)
                raw_area = _ab2_localized_city_label(reg_entity.city_key or reg_entity.city_slug, locale=locale)
            else:
                ref_entry = ref_by_pid.get(pid)
                if not isinstance(ref_entry, dict):
                    continue
                en_val = ref_entry.get('official_name_en')
                if isinstance(en_val, dict):
                    en_val = en_val.get('value')
                zh_val = ref_entry.get('name_zh') or ref_entry.get('name')
                raw_name = zh_val if is_zh else (en_val or zh_val)
                if not isinstance(raw_name, str) or not raw_name.strip():
                    continue
                raw_area = _ab2_localized_city_label(ref_entry.get('city') or ref_entry.get('district_zh'), locale=locale)
        name = _sanitize_ab2_text(raw_name)[:96] or pid
        area = _sanitize_ab2_text(raw_area)[:96] or ('中国' if is_zh else 'China')
        actions = ('focus', 'navigate') if _place_has_verified_coordinates(pid, ref_by_pid.get(pid)) else ('focus',)
        resolved_places.append((pid, name, area, actions))

    if len(resolved_places) == 1:
        pid, name, area, actions = resolved_places[0]
        place_obj = build_place_object(
            place_id=pid,
            name=name,
            area_label=area,
            slot=build_slot(
                list_id=list_id,
                ordinal=1,
                item_ref=str(uuid5(_HARNESS_AB2_NAMESPACE, f'item:{seed}:{pid}')),
            ),
            actions=actions,
            thumb_registry=thumb_registry,
        )
        blocks.append(build_place_card_block(
            block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'place:{seed}:{pid}')),
            place=place_obj,
        ))
    elif len(resolved_places) >= 2:
        candidates = [
            NeutralPlaceCandidate(
                place_id=pid,
                name=name,
                area_label=area,
                is_official=official_guard.match_official_exclusive_id(
                    place_id=pid, place_ref=place_ref_for_id(pid),
                ) is not None,
                traveler_fit_bps=max(5000, 9500 - idx * 500),
                actions=actions,
            )
            for idx, (pid, name, area, actions) in enumerate(resolved_places[:3])
        ]
        blocks.append(build_neutral_place_carousel_block(
            block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'carousel:{seed}')),
            list_id=list_id,
            candidates=candidates,
            release='verified_batch',
            thumb_registry=thumb_registry,
            max_places=3,
        ))

    # 3. Official-exclusive (42/42 ADR-0018 R11) & S1/S2 verified source link cards (strictly filtering S3).
    # RT-03: Emit official_only cards strictly from confirmed turn entities (`place_ids`, `rule_ids`, verified `sources`),
    # NEVER independently from arbitrary retrieved Domain KB block titles or expired blocks.
    # RT-15: Every emitted `scope='source'` card MUST carry a valid official HTTPS URL and emit a synchronized
    # same-turn `LioCitation` with identical `key == target_ref`.
    seen_official = set()
    seen_source_urls = set()
    pending_citations = []

    def _emit_official_exclusive(excl_id, *, ev_seed):
        if excl_id is None or excl_id in seen_official or len(seen_official) >= 3:
            return
        seen_official.add(excl_id)
        blocks.append(build_official_only_link_card_for_venue(
            block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'official:{seed}:{excl_id}')),
            venue_id=excl_id,
            evidence_ref=str(uuid5(_HARNESS_AB2_NAMESPACE, f'evidence:{seed}:{ev_seed}:{excl_id}')),
            policy_ref=policy_ref,
            expires_at=expires_iso,
            locale=locale,
            official_guard=official_guard,
        ))

    def _emit_source_card(*, block_id, evidence_ref, target_ref, label, url, observed_at=None):
        norm_url = _validate_public_official_https_url(url)
        if norm_url is None or not label or norm_url in seen_source_urls:
            return False
        seen_source_urls.add(norm_url)
        blocks.append(build_verified_link_card_block(
            block_id=block_id,
            evidence_ref=evidence_ref,
            target_ref=target_ref,
            scope='source',
            label=label,
            expires_at=expires_iso,
            policy_ref=policy_ref,
        ))
        pending_citations.append(LioCitation(target_ref, label, norm_url, observed_at))
        return True

    # Pre-compute confirmed turn official-exclusive IDs from `place_ids` and `grounding_bundle.rule_ids`,
    # plus shared municipal/government portal hosts that belong to >= 2 venues (e.g. `wglj.gz.gov.cn`,
    # `english.beijing.gov.cn`), so a shared municipal portal URL NEVER spuriously emits an unrelated
    # official-exclusive card (even when `confirmed_official_ids` is empty; P2-1).
    from urllib.parse import urlparse as _urlparse
    confirmed_official_ids = set()
    for pid in place_ids:
        cid = official_guard.match_official_exclusive_id(place_id=pid, place_ref=place_ref_for_id(pid))
        if cid is not None:
            confirmed_official_ids.add(cid)
    if grounding_bundle is not None:
        for rid in getattr(grounding_bundle, 'rule_ids', ()) or ():
            cid = official_guard.match_official_exclusive_id(venue_id=rid)
            if cid is not None:
                confirmed_official_ids.add(cid)
    host_venue_counts = {}
    for venue in getattr(getattr(official_guard, 'gate', None), 'venues', ()) or ():
        for host_name in getattr(venue, 'allowed_official_hosts', ()) or ():
            if isinstance(host_name, str) and host_name:
                host_venue_counts[host_name.lower()] = host_venue_counts.get(host_name.lower(), 0) + 1
    shared_municipal_hosts = frozenset(h for h, cnt in host_venue_counts.items() if cnt >= 2)

    for s_idx, source in enumerate(sources or ()):
        title = getattr(source, 'title', None)
        url = getattr(source, 'url', None)
        key = getattr(source, 'key', f'src-{s_idx}')
        observed_at = getattr(source, 'observed_at', None)
        evidence_ref = str(uuid5(_HARNESS_AB2_NAMESPACE, f'evidence:{seed}:{key}:{s_idx}'))
        excl_by_name = official_guard.match_official_exclusive_id(
            venue_name=title,
            allowed_cities=allowed_cities or None,
        )
        excl_by_url = official_guard.match_official_exclusive_id(
            destination_url=url,
            allowed_cities=allowed_cities or None,
        )
        url_host = (_urlparse(url).hostname or '').lower() if isinstance(url, str) and url.strip() else ''
        is_shared_host = url_host in shared_municipal_hosts
        excl_id = excl_by_name
        if excl_id is None and excl_by_url is not None:
            if excl_by_url in confirmed_official_ids:
                excl_id = excl_by_url
            elif not confirmed_official_ids and not is_shared_host:
                excl_id = excl_by_url
        if excl_id is not None:
            _emit_official_exclusive(excl_id, ev_seed=f'src:{key}:{s_idx}')
        elif url and title and len(blocks) < 8:
            safe_label = _sanitize_ab2_text(title)[:96]
            _emit_source_card(
                block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'source:{seed}:{s_idx}')),
                evidence_ref=evidence_ref,
                target_ref=str(uuid5(_HARNESS_AB2_NAMESPACE, f'target:{seed}:{key}:{s_idx}')),
                label=safe_label,
                url=url,
                observed_at=observed_at,
            )

    # Emit official-exclusive cards for any confirmed turn place across all 42/42 ADR-0018 venues.
    for pid in place_ids:
        excl_id = official_guard.match_official_exclusive_id(place_id=pid, place_ref=place_ref_for_id(pid))
        if excl_id is not None:
            _emit_official_exclusive(excl_id, ev_seed=f'place:{pid}')

    # Project confirmed turn rule_ids + non-expired S1/S2 Domain KB source cards (NEVER S3, NEVER new official cards from KB titles!).
    if grounding_bundle is not None:
        for rid in getattr(grounding_bundle, 'rule_ids', ()) or ():
            excl_id = official_guard.match_official_exclusive_id(venue_id=rid)
            if excl_id is not None:
                _emit_official_exclusive(excl_id, ev_seed=f'rule:{rid}')

        kb_source_cards = 0
        for b_idx, blk in enumerate(getattr(grounding_bundle, 'blocks', ()) or ()):
            # RT-03: Never project cards from expired KB blocks.
            if getattr(blk, 'is_expired', False):
                continue
            # Strict S1/S2 evidence gate: NEVER project S3 / community_experience as official source cards.
            is_s1_s2 = bool(
                getattr(blk, 'is_official', False)
                and str(getattr(blk, 'source_tier', '')).upper() in ('S1', 'S2')
                and getattr(blk, 'evidence_level', '') != 'community_experience'
            )
            if not is_s1_s2:
                continue
            urls = [
                valid_u
                for u in (getattr(blk, 'source_urls', ()) or ())
                if (valid_u := _validate_public_official_https_url(u)) is not None
            ]
            if not urls or kb_source_cards >= 3 or len(blocks) >= 12:
                continue
            primary_url = urls[0]
            # If this block's URL matches an already-emitted official_only card, avoid emitting a duplicate source card.
            url_excl = official_guard.match_official_exclusive_id(destination_url=primary_url)
            if url_excl is not None and url_excl in seen_official:
                continue
            safe_label = _ab2_kb_source_label(blk, locale=locale)
            if not safe_label:
                continue
            checked_on = getattr(blk, 'checked_on', None)
            if _emit_source_card(
                block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'kb-source:{seed}:{blk.entry_id}:{b_idx}')),
                evidence_ref=str(uuid5(_HARNESS_AB2_NAMESPACE, f'kb-evidence:{seed}:{blk.entry_id}')),
                target_ref=str(uuid5(_HARNESS_AB2_NAMESPACE, f'kb-target:{blk.entry_id}:{primary_url}')),
                label=safe_label,
                url=primary_url,
                observed_at=checked_on if isinstance(checked_on, str) and checked_on.strip() else None,
            ):
                kb_source_cards += 1

    # 4. Authorized tool chips (closed 22-tool matrix, max 3 chips).
    auth_tools = resolve_authorized_tools()
    tool_entries = []
    seen_tools = set()
    for blk in reply_blocks or ():
        if getattr(blk, 'type', None) == 'inline_tool_action':
            mapped = _AB2_INLINE_TOOL_MAP.get(getattr(blk, 'action', ''))
            if mapped and mapped in auth_tools and mapped not in seen_tools:
                seen_tools.add(mapped)
                tool_entries.append((mapped, None))
    for card in cards or ():
        if getattr(card, 'kind', None) == 'driver' and 'taxi' in auth_tools and 'taxi' not in seen_tools:
            seen_tools.add('taxi')
            tool_entries.append(('taxi', None))
        elif getattr(card, 'kind', None) == 'local_help' and 'local-support' in auth_tools and 'local-support' not in seen_tools:
            seen_tools.add('local-support')
            tool_entries.append(('local-support', None))
    if grounding_bundle is not None and len(tool_entries) < 3:
        from .kb_harness_bridge import map_grounding_tools
        for tool_id in map_grounding_tools(grounding_bundle, max_tools=3):
            if tool_id in auth_tools and tool_id not in seen_tools:
                seen_tools.add(tool_id)
                tool_entries.append((tool_id, None))
                if len(tool_entries) >= 3:
                    break
    if tool_entries:
        blocks.append(build_tool_action_strip_block(
            block_id=str(uuid5(_HARNESS_AB2_NAMESPACE, f'tools:{seed}')),
            entries=tool_entries[:3],
            authorized_tools=auth_tools,
        ))

    batch = build_answer_block_v2_batch(
        batch_id=batch_id,
        view_ref=view_ref,
        revision=1,
        risk='R2',
        release='verified_batch',
        blocks=blocks[:24],
        projection_id=projection_id,
        authority_ref=authority_ref,
        now=eval_now,
        authorized_tools=auth_tools,
        official_guard=official_guard,
    )
    if authorized_citations_out is not None and batch is not None:
        emitted_source_refs = {
            blk['target_ref']
            for blk in batch.get('blocks', ())
            if blk.get('kind') == 'verified_link_card' and blk.get('scope') == 'source'
        }
        authorized_citations_out.extend(
            cit for cit in pending_citations if cit.key in emitted_source_refs
        )
    return batch


class HarnessDispatch:
    def __init__(self, legacy, database, *, enabled=harness_enabled, mask=None, memory_intent=None, programs=None, trace=None,
                 state=None, classify=None, classify_ambiguous=False, trip_in_dynamic_tail=True, dual_form=True,
                 erasure_commit=None, no_legacy_fallback=None, answer_block_v2=None):
        self._old, self.database = legacy, database
        self._enabled, self._mask = enabled, mask
        self._memory_intent, self._programs, self._trace = memory_intent, dict(programs or {}), trace
        self._classify, self._classify_ambiguous = classify, bool(classify_ambiguous)
        self._trip_in_dynamic_tail = bool(trip_in_dynamic_tail)
        self._dual_form = bool(dual_form)
        self._erasure_commit = erasure_commit
        self._no_legacy_fallback = no_legacy_fallback
        self._answer_block_v2 = answer_block_v2
        self._entity_refs = OrderedDict()
        self._erasure_epochs = OrderedDict()
        self._entity_refs_lock = threading.Lock()
        self._counters_lock = threading.Lock()
        self._v4_harness_entry_count = 0
        self._legacy_planning_entry_count = 0
        self._fallback_blocked_count = 0
        self._ws2_geo_resolution_count = 0
        self._ws3_answer_block_v2_count = 0
        # `mask` (#2661 S-5) is applied to the earlier turns there and to the current message here, so each is the same
        # bytes every time it is sent.
        self._state = shared_state(database, mask) if state is None else state

    def _answer_block_v2_active(self):
        explicit = getattr(self, '_answer_block_v2', None)
        return answer_block_v2_enabled() if explicit is None else bool(explicit)

    def _no_legacy_fallback_active(self):
        # R14: when the retired legacy planner is absent (`_old is None`), NEVER attempt silent fallback.
        if getattr(self, '_old', None) is None:
            return True
        explicit = getattr(self, '_no_legacy_fallback', None)
        return v4_no_legacy_fallback_enabled() if explicit is None else bool(explicit)

    @property
    def v4_harness_entry_count(self):
        lock = getattr(self, '_counters_lock', None)
        if lock is None:
            return 0
        with lock:
            return self._v4_harness_entry_count

    @property
    def legacy_planning_entry_count(self):
        lock = getattr(self, '_counters_lock', None)
        if lock is None:
            return 0
        with lock:
            return self._legacy_planning_entry_count

    @property
    def fallback_blocked_count(self):
        lock = getattr(self, '_counters_lock', None)
        if lock is None:
            return 0
        with lock:
            return self._fallback_blocked_count

    def telemetry_counters(self):
        lock = getattr(self, '_counters_lock', None)
        if lock is not None:
            with lock:
                ws2_cnt = getattr(self, '_ws2_geo_resolution_count', 0)
                ws3_cnt = getattr(self, '_ws3_answer_block_v2_count', 0)
        else:
            ws2_cnt = 0
            ws3_cnt = 0
        return {
            'v4_harness_entry_count': self.v4_harness_entry_count,
            'legacy_planning_entry_count': self.legacy_planning_entry_count,
            'fallback_blocked_count': self.fallback_blocked_count,
            'ws2_geo_resolution_count': ws2_cnt,
            'ws3_answer_block_v2_count': ws3_cnt,
        }

    def _ensure_ref_stores(self):
        lock = getattr(self, '_entity_refs_lock', None)
        if lock is None:
            lock = threading.Lock()
            self._entity_refs_lock = lock
            self._entity_refs = OrderedDict()
            self._erasure_epochs = OrderedDict()
        return lock

    def _get_entity_refs(self, key):
        lock = getattr(self, '_entity_refs_lock', None)
        if lock is None:
            return None
        with lock:
            snap = self._entity_refs.get(key)
            if snap is not None:
                self._entity_refs.move_to_end(key)
            return snap

    def _set_entity_refs(self, key, snapshot):
        with self._ensure_ref_stores():
            self._entity_refs[key] = snapshot
            self._entity_refs.move_to_end(key)
            while len(self._entity_refs) > _ENTITY_REFS_KEPT:
                self._entity_refs.popitem(last=False)

    def _bump_erasure_epoch(self, scope):
        with self._ensure_ref_stores():
            bumped = self._erasure_epochs.get(scope, 0) + 1
            self._erasure_epochs[scope] = bumped
            self._erasure_epochs.move_to_end(scope)
            while len(self._erasure_epochs) > _ENTITY_REFS_KEPT:
                self._erasure_epochs.popitem(last=False)
            return bumped

    def _erasure_epoch_offset(self, scope):
        lock = getattr(self, '_entity_refs_lock', None)
        if lock is None:
            return 0
        with lock:
            return self._erasure_epochs.get(scope, 0)

    def _scope_epoch(self, worker, binding, *, entity_refs=None):
        base = None
        captured = getattr(worker, 'memory_run', None)
        snap = getattr(captured, 'snapshot', None) if captured is not None else None
        snap_epoch = getattr(snap, 'epoch', None) if snap is not None else None
        database = getattr(self, 'database', None)
        if type(snap_epoch) is int and snap_epoch >= 0:
            base = snap_epoch
        elif database is not None and hasattr(database, 'connect'):
            try:
                with database.connect(binding.scope) as db:
                    row = db.execute('SELECT epoch FROM cj_memory_scope WHERE scope=%s', (binding.scope,)).fetchone()
                if row is not None and type(row[0]) is int and row[0] >= 0:
                    base = row[0]
            except Exception:
                base = None
        offset = self._erasure_epoch_offset(binding.scope)
        if base is not None:
            return base + offset
        if offset > 0:
            ref_epoch = getattr(entity_refs, 'scope_epoch', None)
            if type(ref_epoch) is int and ref_epoch >= 0:
                return max(ref_epoch, offset)
            return offset
        ref_epoch = getattr(entity_refs, 'scope_epoch', None)
        return ref_epoch if type(ref_epoch) is int and ref_epoch >= 0 else None

    @staticmethod
    def _record_observed_place_refs(snapshot, place_refs, *, scope_epoch=None):
        from .lio_harness.active_decision import EntityRefSnapshot
        if not place_refs:
            return snapshot
        current = snapshot if snapshot is not None else EntityRefSnapshot(scope_epoch=scope_epoch)
        existing_ids = {ref.entity_id for ref in current.refs if not ref.tombstoned and ref.entity_id}
        existing_labels = {(ref.label or '').casefold() for ref in current.refs if not ref.tombstoned and ref.label}
        changed = False
        for place in place_refs.values():
            if not isinstance(place, dict):
                continue
            eid = place.get('provider_id')
            eid = eid if isinstance(eid, str) and eid.strip() else None
            name_en = place.get('official_name_en')
            if isinstance(name_en, dict):
                name_en = name_en.get('value')
            label = (name_en if isinstance(name_en, str) and name_en.strip() else place.get('name_zh') or place.get('name'))
            if not isinstance(label, str) or not label.strip():
                continue
            cleaned = ' '.join(label.split()).strip()
            if (eid and eid in existing_ids) or cleaned.casefold() in existing_labels:
                continue
            current = current.append(cleaned, kind='place', entity_id=eid)
            if eid:
                existing_ids.add(eid)
            existing_labels.add(cleaned.casefold())
            changed = True
        return current if changed else snapshot

    def __getattr__(self, name):
        # Everything but `execute` is the old object's: scene_context, answer_context, safety_originals, legacy, ...
        # (`_old` itself is read without coming back here, so a copy that has no state yet fails plainly.)
        try:
            old = object.__getattribute__(self, '_old')
        except AttributeError:
            raise AttributeError(name) from None
        return getattr(old, name)

    def _new_chain(self, worker, binding, state, text, original):
        """(run, result): result None when the new chain did not answer and began nothing."""
        run = _Run(worker, binding, state)
        try:
            result = self._turn(run, text, original)
        except Exception as error:
            from cj_agent.worker import ModelMaskFailed, _NEVER_SWALLOWED
            if isinstance(error, (*_NEVER_SWALLOWED, ModelMaskFailed)) or run.begun or run.state is not run.first:
                raise
            # Nothing metered was begun and nothing was written: the old chain answers, as if the switch were off.
            self._log(binding, 'error:' + type(error).__name__, None)
            result = None
        return run, result

    def notices(self, scope):
        """#3089 step 1: the worker leads with the reviewed lines for what only #3079's patterns find, as the new chain's
        gate would, for an account the new chain is on for: a turn it declines (a trip edit) still gets them first."""
        return bool(self._enabled(scope))

    def safety_first(self, worker, binding, state, text, original):
        """#3076 (CJ_LIO_SAFETY_FIRST): a message the gate leads on, recognised by the worker before any branch. Only the
        new chain may answer it here (its gate opens the fixed channel with the reviewed lines); the old planning
        programs never do. None: the switch is off for the account or the new chain declined, having begun nothing; the
        worker then leads with the reviewed lines itself and the ordinary answer follows."""
        if not self._enabled(binding.scope):
            return None
        if self._mask is not None:
            # The new chain recognises the masked text: when masking hides what the worker found, its gate would not lead,
            # so the worker leads instead (#3078 review).
            from cj_agent.worker import ModelMaskFailed, _NEVER_SWALLOWED
            from .lio_safety_gate import LEAD_KEYS, recognise
            try:
                masked = self._mask(text)
            except (*_NEVER_SWALLOWED, ModelMaskFailed):
                raise
            except Exception:
                masked = None  # a failing mask must not cost the lead: the worker leads (#3078 review 2)
            # The gate routes on the rules before #3079 alone (#3089 step 1), so the check reads those.
            if not isinstance(masked, str) or not LEAD_KEYS.intersection(recognise(masked, acute=False)):
                self._log(binding, 'declined:safety_masked', None)
                return None
        run, result = self._new_chain(worker, binding, state, text, original)
        return None if result is None else run.state

    def _fail_closed_no_legacy(self, run, text, original, *, reason):
        """Spec §6.2 / Case #26: emit fail-closed reply without ever falling back to retired legacy planning."""
        from cj_message.lio_context_given import clear_notes
        clear_notes(run.binding.run_id)
        lock = getattr(self, '_counters_lock', None)
        if lock is not None:
            with lock:
                self._fallback_blocked_count += 1
        lang = 'zh' if _effective_locale(text, getattr(original, 'locale', 'zh')) == 'zh' else 'en'
        fail_text = _V4_FAIL_CLOSED_FALLBACK_TEXT[lang]
        fail_trace = dict(
            execution_version='v4_harness',
            outcome='fail_closed',
            reason=reason,
            fallback_to_legacy=False,
            supplier_switched=False,
            preserved_capabilities=['read', 'help', 'receipt', 'erasure'],
            legacy_planning_entry_count=self.legacy_planning_entry_count,
            v4_harness_entry_count=self.v4_harness_entry_count,
        )
        trace_port = self._trace if self._trace is not None else TraceStore(run.binding)
        if trace_port is not None:
            trace_port.record(fail_trace)
        run.event('text_delta', fail_text)
        run.event('completed')
        self._log(run.binding, 'fail_closed:' + reason, None)
        return run.state

    def is_enabled_for(self, scope):
        """True when the new harness chain is active (or fail-closed no-legacy mode is on) for `scope`."""
        return bool(self._enabled(scope)) or self._no_legacy_fallback_active()

    def try_harness(self, worker, binding, state, text, original):
        """P07: run ONLY the new Harness/intent chain before legacy `lio_edit` replacement matching.

        Returns the completed RUN state when Harness answered (or failed closed under no-legacy mode),
        or None when Harness is off (with legacy allowed) or declined before any metered call so the
        worker can fall through to memory commands / narrowed legacy edit / legacy planning.
        """
        no_legacy = self._no_legacy_fallback_active()
        lock = getattr(self, '_counters_lock', None)
        if not self._enabled(binding.scope):
            if no_legacy:
                if lock is not None:
                    with lock:
                        self._v4_harness_entry_count += 1
                return self._fail_closed_no_legacy(
                    _Run(worker, binding, state), text, original, reason='harness_disabled_no_legacy_fallback'
                )
            return None
        if lock is not None:
            with lock:
                self._v4_harness_entry_count += 1
        run, result = self._new_chain(worker, binding, state, text, original)
        if result is None:
            if no_legacy:
                return self._fail_closed_no_legacy(run, text, original, reason='no_legacy_fallback')
            return None
        return run.state

    def execute_legacy(self, worker, binding, state, text, original):
        """Run the wrapped legacy planning object after Harness declined (only when legacy fallback is allowed)."""
        lock = getattr(self, '_counters_lock', None)
        if lock is not None:
            with lock:
                self._legacy_planning_entry_count += 1
        answered = self._old.execute(worker, binding, state, text, original)
        if answered is None:
            _audit.info('LIO_LEGACY_PATH run_id=%s path=ordinary', binding.run_id)
        return answered

    def execute(self, worker, binding, state, text, original):
        no_legacy = self._no_legacy_fallback_active()
        lock = getattr(self, '_counters_lock', None)
        if not self._enabled(binding.scope):
            if no_legacy:
                if lock is not None:
                    with lock:
                        self._v4_harness_entry_count += 1
                return self._fail_closed_no_legacy(
                    _Run(worker, binding, state), text, original, reason='harness_disabled_no_legacy_fallback'
                )
            if lock is not None:
                with lock:
                    self._legacy_planning_entry_count += 1
            return self._old.execute(worker, binding, state, text, original)
        if lock is not None:
            with lock:
                self._v4_harness_entry_count += 1
        run, result = self._new_chain(worker, binding, state, text, original)
        if result is None:
            if no_legacy:
                return self._fail_closed_no_legacy(run, text, original, reason='no_legacy_fallback')
            return self.execute_legacy(worker, binding, state, text, original)
        return run.state

    def _log(self, binding, outcome, intent):
        _audit.info('LIO_HARNESS_TURN run_id=%s outcome=%s intent=%s', binding.run_id, outcome, intent or '-')

    def _profile(self, worker, binding):
        """The answer-turn profile this account already has, or None: the new chain needs a native, incremental turn
        and the nationwide tools."""
        from cj_agent.provider import M4_NATIVE_TURN_BUFFERED, M4_NATIVE_TURN_STREAM
        from .local_app import ISSUER, scope_for
        tools = worker.tools
        is_national = (tools is not None and (
            tools.services.is_national_scope(binding.scope)
            if hasattr(tools.services, 'is_national_scope')
            else binding.scope in {scope_for(ISSUER, subject) for subject in tools.services.national_subjects}
        ))
        if not is_national:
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
        if (tools.is_buffered_streaming(binding.scope) if hasattr(tools, 'is_buffered_streaming')
                else binding.scope in tools.buffered_streaming_scopes):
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
        masked_text = text if self._mask is None else self._mask(text)
        locale = _effective_locale(masked_text, original.locale)
        raw_journey_city = _validate_city_slot(getattr(original, 'journey_city', None), 'journey_city')
        raw_attached = getattr(original, 'attached_entity', None)
        if raw_attached is not None and getattr(raw_attached, 'city', None) is not None:
            _validate_city_slot(raw_attached.city, 'attached_entity.city')
        request = TurnRequest(
            binding.run_id, binding.scope, binding.message_id, masked_text, locale, today,
            muted=getattr(original, 'muted_reminder_kinds', ()),
            journey_city=raw_journey_city,
            attached_entity=raw_attached,
            visual_input=getattr(original, 'visual_input', None),
        )
        # The state is read once, here: under the Memory mask when CJ_LIO_MEMORY_MASK is on (memory_masker), and
        # noted for this RUN's lio_context_given record as it is read (#2643; the worker began the record and this
        # runs in its call, inside running(run_id)). A turn that then goes back to the old chain keeps those notes:
        # the old chain adds its own and the worker records both, which can only withhold more later, never less.
        inner = self._state
        loading = _LOADING.set((binding, locale))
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
        # v3 cross-review: evaluate R-0 memory_intent first so recogniser errors fail closed to the old chain
        # (#2698 review P2-8) and R-0 pure memory commands/queries keep ownership; otherwise run mixed-intent
        # erasure extraction + tombstone-preserving EntityRefSnapshot + scope_epoch binding.
        # Timing/honesty contract (lio_memory_commands.py:326,440): NEVER emit DISCREET_ERASURE_CONFIRMATION
        # ("cleared ... will not keep or mention") unless an explicit durable `erasure_commit` callback actually
        # committed durable deletion; otherwise emit the honest R-0 zero-echo notice pointing to the Memory page.
        from cj_message.lio_memory_commands import REPLIES as MEMORY_REPLIES, extract_mixed_erasure
        from .lio_harness.data import Reply, TurnResult
        pre_memory = self._memory_intent(request, state) if self._memory_intent is not None else None
        stretch_key = (
            binding.scope,
            state.stretch.start_message_id if state.stretch is not None else getattr(binding, 'conversation_id', binding.run_id),
        )
        entity_refs = state.entity_refs if state.entity_refs is not None else self._get_entity_refs(stretch_key)
        mixed_erasure = None if pre_memory is not None else extract_mixed_erasure(masked_text, locale=locale)
        skip_memory_extract = mixed_erasure is not None
        durable_erased = False
        erasure_note = None
        if mixed_erasure is not None:
            erasure_commit = getattr(self, '_erasure_commit', None)
            if not mixed_erasure.remainder and not callable(erasure_commit):
                # Pure erasure request without a follow-up question and without a durable in-chat
                # deletion backend: never hijack or fabricate a "cleared" confirmation; keep
                # skip_memory_extract=True and let the existing R-0 / harness flow handle it.
                mixed_erasure = None
        if mixed_erasure is not None:
            erasure_commit = getattr(self, '_erasure_commit', None)
            if callable(erasure_commit) and erasure_commit(worker, binding, mixed_erasure) is True:
                durable_erased = True
                erasure_note = mixed_erasure.confirmation_text
            elif not mixed_erasure.remainder:
                # Durable callback declined/failed for a pure erasure turn: do not emit false confirmation.
                mixed_erasure = None
            else:
                erasure_lang = 'zh' if mixed_erasure.locale == 'zh' else 'en'
                erasure_note = _HONEST_MIXED_ERASURE_NOTE[erasure_lang]
        if mixed_erasure is not None:
            self._bump_erasure_epoch(binding.scope)
            scope_epoch = self._scope_epoch(worker, binding, entity_refs=entity_refs)
            if entity_refs is not None:
                entity_refs = entity_refs.tombstone_matching(
                    mixed_erasure.targets,
                    reason='user_erasure',
                    new_scope_epoch=scope_epoch,
                )
                self._set_entity_refs(stretch_key, entity_refs)
            redacted_history = _redact_erased_history(getattr(state, 'history', ()), mixed_erasure.targets, locale)
            raw_earlier = getattr(state, 'earlier', '')
            redacted_earlier = redact_erased_earlier(raw_earlier, mixed_erasure.targets)
            raw_updates = getattr(state, 'updates', ())
            redacted_updates = tuple(
                line for line in raw_updates if not _text_mentions_target(line, mixed_erasure.targets)
            )
            state_updates = {'erased_targets': mixed_erasure.targets}
            if entity_refs is not None:
                state_updates['entity_refs'] = entity_refs
            if redacted_history is not getattr(state, 'history', ()):
                state_updates['history'] = redacted_history
            if redacted_earlier != raw_earlier:
                state_updates['earlier'] = redacted_earlier
            if len(redacted_updates) != len(raw_updates):
                state_updates['updates'] = redacted_updates
            state = replace(state, **state_updates)
            if not mixed_erasure.remainder:
                # Pure concrete-entity erasure with no follow-up question: zero model calls, zero memory
                # extraction, honest zero-echo reply (discreet confirmation ONLY if durable_erased is True),
                # clear pre-route context notes (no prior turn reached any model), and bumped scope_epoch.
                from cj_message.lio_context_given import clear_notes
                clear_notes(run.binding.run_id)
                run.event('text_delta', erasure_note)
                self._record_given(run)
                self._record_memory(run)
                run.event('completed')
                outcome_name = 'mixed_erasure' if durable_erased else 'mixed_erasure_honest'
                erasure_trace = dict(
                    outcome=outcome_name,
                    mixed_erasure=True,
                    durable_erased=durable_erased,
                    scope_epoch=scope_epoch,
                )
                trace_port = self._trace if self._trace is not None else TraceStore(binding)
                if trace_port is not None:
                    trace_port.record(erasure_trace)
                self._log(binding, outcome_name, 'memory_command')
                return TurnResult('reply', Reply(erasure_note), trace=erasure_trace)
            # Strip erased target clause before routing, city resolution, or model dispatch so erased terms
            # never enter prompts or tool arguments.
            request = replace(request, text=mixed_erasure.remainder)
        else:
            if entity_refs is not None and state.entity_refs is None:
                state = replace(state, entity_refs=entity_refs)
            scope_epoch = self._scope_epoch(worker, binding, entity_refs=entity_refs)
        turn_memory_intent = self._memory_intent
        if self._memory_intent is not None and mixed_erasure is None:
            orig_text = request.text
            orig_fn = self._memory_intent

            def turn_memory_intent(req, st, _orig_text=orig_text, _cached=pre_memory, _fn=orig_fn):
                return _cached if req.text == _orig_text else _fn(req, st)
        programs = {**BUILT_IN_PROGRAMS, **self._programs}
        # Memoize lightweight semantic router per turn so pre-routing and handle_turn invoke it at most once.
        classify_port = getattr(self, '_classify', None)
        classify_ambiguous = getattr(self, '_classify_ambiguous', False)
        turn_classify = None
        if classify_port is not None:
            cached_classify = []

            def turn_classify(req, st):
                if not cached_classify:
                    cached_classify.append(classify_port(req, st))
                return cached_classify[0]
        no_legacy_active = self._no_legacy_fallback_active()
        # Routed once here, by rules first (zero extra latency); classify runs only on misses or opted-in ambiguity.
        trip_edit = editable if trip_edit_enabled() else None
        route = route_intent(request, state, safety_gate(request, state), classify=turn_classify,
                             memory_intent=turn_memory_intent,
                             trip_edit=trip_edit and _editable_on_turn_gate,
                             classify_ambiguous=classify_ambiguous,
                             v4_no_legacy_fallback=no_legacy_active)
        channel = route.intent.channel
        if channel == 'legacy' or channel == 'program' and route.intent.key not in programs:
            if mixed_erasure is not None:
                # Never fall back to the legacy chain with unstripped erased targets in raw `text`.
                from cj_message.lio_context_given import clear_notes
                clear_notes(run.binding.run_id)
                run.event('text_delta', erasure_note)
                self._record_given(run)
                self._record_memory(run)
                run.event('completed')
                outcome_name = 'mixed_erasure' if durable_erased else 'mixed_erasure_honest'
                erasure_trace = dict(
                    outcome=outcome_name,
                    mixed_erasure=True,
                    durable_erased=durable_erased,
                    scope_epoch=scope_epoch,
                )
                trace_port = self._trace if self._trace is not None else TraceStore(binding)
                if trace_port is not None:
                    trace_port.record(erasure_trace)
                self._log(binding, outcome_name, route.intent.key)
                return TurnResult('reply', Reply(erasure_note), trace=erasure_trace)
            self._log(binding, 'declined:' + ('legacy_intent' if channel == 'legacy' else 'no_program'), route.intent.key)
            return None
        turn_prose = None
        if channel in ('model', 'fixed'):
            # Read once for the turn using stripped `request.text` (never unstripped erased text);
            # every model call of it starts with these messages (WorkerModel.complete).
            run.memory, held = answer_memory(worker, binding, request.text)
            if mixed_erasure is not None and run.memory and any(
                isinstance(msg, dict) and _text_mentions_target(msg.get('content'), mixed_erasure.targets)
                for msg in run.memory
            ):
                # Do not hand stored memory containing erased targets to this turn's model call;
                # keep `memory='empty'` + `memory_filtered=True` per TurnState (#3326 P2-1).
                run.memory = ()
                held = 'empty'
                state = replace(state, memory=held, memory_filtered=True, memory_items=())
            else:
                state = replace(state, memory=held, memory_filtered=memory_filtered(worker, request.text, run.memory))
            # Evaluate prose_enabled() and render @3 at most once per turn; pass the fixed result to handle_turn
            # so a hot-switch flip mid-turn can never silently drop memory or double-inject @1 and @3.
            from .lio_memory_prose import prose_enabled, render_memory_prose
            items = getattr(state, 'memory_items', ())
            if prose_enabled() and held == 'given' and items:
                candidate = render_memory_prose(
                    items,
                    service_prefs=getattr(state, 'service_prefs', None),
                    planning_slots=getattr(state, 'planning_slots', None),
                    today=request.today,
                    locale=request.locale,
                )
                if candidate is not None and _prose_aligned_with_memory_run(worker, run.memory, candidate):
                    turn_prose = candidate
                    run.prose_active = True
                elif candidate is not None:
                    _audit.info('LIO_HARNESS_PROSE_UNALIGNED run_id=%s', binding.run_id)
        city, city_tools = None, ()
        geo_resolution = None
        editing = EDIT_TRIP in route.intent.tools
        # The trip_edit route has edit_trip only: no city tool can be called on it, so no city is looked up (metered).
        if channel in ('model', 'fixed') and not editing:
            # WS-2 mainline wiring (#A02 ARCH-P0-2): run the 8-locale GB/T 2260 geo state machine on every
            # model/fixed non-edit turn so multi-city queries (e.g. 广佛) & 300+ nationwide cities resolve cleanly.
            try:
                geo_resolution = resolve_geo_intent(request.text, locale=locale)
                run.geo_resolution = geo_resolution
                lock = getattr(self, '_counters_lock', None)
                if lock is not None:
                    with lock:
                        self._ws2_geo_resolution_count = getattr(self, '_ws2_geo_resolution_count', 0) + 1
            except Exception as exc:
                _audit.info('LIO_HARNESS_WS2_GEO_ERROR run_id=%s error=%s', binding.run_id, type(exc).__name__)
                geo_resolution = None
            term = _weather_destination(run, request.text, state)
            if term is not None:
                city_tools = ('weather', 'visitor_fact')
            else:
                term, for_map = _place_destination(run, request.text, state, route.intent.key)
                ws2_supplied = False
                if term is None and route.intent.key in ('trip_compare_decide', 'trip_draft_plan'):
                    term = _trip_plan_city(request.text)
                if term is None and geo_resolution is not None:
                    ws2_term = _ws2_city_term(geo_resolution, request.text, route.intent.key)
                    if ws2_term is not None:
                        term = ws2_term
                        ws2_supplied = True
                if for_map:
                    city_tools = ('place_search', 'place_detail', 'place_route', 'transit_route', 'visitor_fact')
                elif route.intent.key in ('trip_compare_decide', 'trip_draft_plan'):
                    city_tools = ('place_search', 'place_detail', 'place_route', 'transit_route', 'weather', 'visitor_fact')
                elif route.intent.key == 'payment':
                    city_tools = ('visitor_fact',)
                elif ws2_supplied:
                    city_tools = ('place_search', 'place_detail', 'place_route', 'transit_route', 'visitor_fact')
            if term is not None:
                city = self._city(run, term)
            else:
                fallback_city = request.journey_city
                if fallback_city is None and request.attached_entity is not None:
                    fallback_city = request.attached_entity.city
                if isinstance(fallback_city, City):
                    city = City(fallback_city.name, fallback_city.adcode)
                elif isinstance(fallback_city, str) and fallback_city.strip():
                    city = self._city(run, fallback_city.strip())
                if city is not None and not city_tools:
                    if route.intent.key == 'weather':
                        city_tools = ('weather', 'visitor_fact')
                    elif route.intent.key in ('trip_compare_decide', 'trip_draft_plan'):
                        city_tools = ('place_search', 'place_detail', 'place_route', 'transit_route', 'weather', 'visitor_fact')
                    elif route.intent.key == 'payment':
                        city_tools = ('visitor_fact',)
                    else:
                        city_tools = ('place_search', 'place_detail', 'place_route', 'transit_route', 'visitor_fact')
        # Only a server-confirmed city (from this RUN's lookup or pre-confirmed City on journey_city) reaches the tools.
        state = replace(state, city=None if city is None else City(city.name, city.adcode))
        edit = (lambda call, asked, seen: edit_trip(self.database, run, call, asked, seen, mask=self._mask)) if editing else None
        worker_tools = WorkerTools(run, city, locale == 'zh', city_tools=city_tools, edit=edit,
                                   dual_form=getattr(self, '_dual_form', True), locale=locale)
        ports = Ports(state=_Loaded(state, inner), model=WorkerModel(run, profile, trip_edit=editing, tools_port=worker_tools),
                      tools=worker_tools,
                      trip_edit=trip_edit, classify=turn_classify, classify_ambiguous=classify_ambiguous,
                      trace=self._trace if self._trace is not None else TraceStore(binding),
                      programs=self._programs, memory_intent=turn_memory_intent, shows_cards=True,
                      memory_prose=turn_prose, trip_in_dynamic_tail=getattr(self, '_trip_in_dynamic_tail', True),
                      scope_epoch=scope_epoch,
                      v4_no_legacy_fallback=no_legacy_active)
        result = handle_turn(request, ports)
        if not result.handled:
            # Only a program that could not answer gets here, and it has begun nothing (the city is not looked up for it).
            if run.begun or run.state is not run.first:
                raise RuntimeError('the new chain declined after it had begun')
            if mixed_erasure is not None:
                from cj_message.lio_context_given import clear_notes
                clear_notes(run.binding.run_id)
                run.event('text_delta', erasure_note)
                self._record_given(run)
                self._record_memory(run)
                run.event('completed')
                outcome_name = 'mixed_erasure' if durable_erased else 'mixed_erasure_honest'
                erasure_trace = dict(
                    result.trace,
                    outcome=outcome_name,
                    mixed_erasure=True,
                    durable_erased=durable_erased,
                    scope_epoch=scope_epoch,
                )
                trace_port = self._trace if self._trace is not None else TraceStore(binding)
                if trace_port is not None:
                    trace_port.record(erasure_trace)
                self._log(binding, outcome_name, route.intent.key)
                return TurnResult('reply', Reply(erasure_note), trace=erasure_trace)
            self._log(binding, 'declined:' + str(result.reason), route.intent.key)
            return None
        place_refs = getattr(run, 'place_refs', None)
        if place_refs:
            updated_refs = self._record_observed_place_refs(entity_refs, place_refs, scope_epoch=scope_epoch)
            if updated_refs is not None:
                self._set_entity_refs(stretch_key, updated_refs)
        from cj_message.lio_context import LioCitation
        from .lio_harness.failure import HIGH_RISK_CONTRACTS, conservative_text, is_high_risk_route
        emitted_citation_keys = set()
        for source in result.reply.sources:
            # compose keeps the original Source objects. A fact card can win the same key independently.
            if any(source is unverified for unverified in run.mismatched_place_sources):
                continue
            emitted_citation_keys.add(source.key)
            run.event('effect_committed', LioCitation(source.key, source.title, source.url, source.observed_at).effect())
        # Compute final_text BEFORE emitting blocks_effect so text_delta and blocks_effect stay 100% in sync.
        reply_text = result.reply.text
        noticed = result.trace.get('notice_lead')
        if noticed and getattr(worker, 'lio_notice_led', None) == binding.run_id and reply_text.startswith(noticed.strip()):
            # #3089 step 1: the worker already wrote these reviewed lines first (CJ_LIO_SAFETY_FIRST); not twice.
            reply_text = reply_text[len(noticed.strip()):].lstrip('\n')
        final_route = result.trace.get('route') if isinstance(result.trace, dict) else None
        if isinstance(final_route, dict) and 'contract' in final_route and 'channel' in final_route:
            high_risk = (final_route['contract'] in HIGH_RISK_CONTRACTS
                         or final_route['channel'] == 'fixed_only'
                         or is_high_risk_route(route))
        else:
            high_risk = True
        final_text = reply_text if reply_text.strip() else conservative_text(request, high_risk=high_risk)
        prepended_erasure = False
        if erasure_note is not None and not final_text.startswith(erasure_note):
            final_text = erasure_note + '\n\n' + final_text
            prepended_erasure = True
        # LIO-answer-rich.2 (#2836): the reply's catalogue cards, one effect, after the sources and before the text, so a
        # reader never sees the text of a reply whose cards are still to come. Written whatever App reads it later; a
        # reply with no card that passes the catalogue writes none. Older images ignore the prefix.
        shown = show_effect(result.reply.cards)
        if shown is not None:
            run.event('effect_committed', shown)
        reply_blocks = getattr(result.reply, 'blocks', ())
        if reply_blocks and prepended_erasure:
            synced_blocks = []
            patched = False
            for blk in reply_blocks:
                if not patched and getattr(blk, 'type', None) == 'text' and isinstance(getattr(blk, 'body', None), str):
                    body = blk.body
                    if not body.startswith(erasure_note):
                        blk = replace(blk, body=erasure_note + '\n\n' + body)
                    patched = True
                synced_blocks.append(blk)
            reply_blocks = tuple(synced_blocks)
        if reply_blocks and needs_blocks_effect(reply_blocks, shown=shown):
            encoded_blocks = blocks_effect(reply_blocks)
            if encoded_blocks is not None:
                run.event('effect_committed', encoded_blocks)
        # WS-3 mainline wiring (#A02 ARCH-P0-2): emit validated closed `AnswerBlock.v2` (`lio_answer_block_v2:`)
        # effect before `text_delta` when enabled, emitting synchronized `LioCitation` effects with matching
        # `target_ref` keys right before `lio_answer_block_v2:` (RT-15).
        if self._answer_block_v2_active():
            try:
                ab2_now = datetime.now(timezone.utc)
                ab2_citations = []
                ab2_batch = _build_harness_answer_block_v2(
                    binding=binding,
                    final_text=final_text,
                    sources=tuple(
                        s for s in result.reply.sources
                        if not any(s is unverified for unverified in run.mismatched_place_sources)
                    ),
                    cards=result.reply.cards,
                    reply_blocks=reply_blocks,
                    place_refs=place_refs,
                    geo_resolution=geo_resolution,
                    locale=locale,
                    now_utc=ab2_now,
                    grounding_bundle=getattr(result, 'grounding_bundle', None),
                    authorized_citations_out=ab2_citations,
                )
                if ab2_batch is not None:
                    encoded_ab2 = encode_answer_block_v2_effect(
                        ab2_batch,
                        now=ab2_now,
                        authorized_tools=resolve_authorized_tools(),
                    )
                    for cit in ab2_citations:
                        if cit.key not in emitted_citation_keys:
                            emitted_citation_keys.add(cit.key)
                            run.event('effect_committed', cit.effect())
                    run.event('effect_committed', encoded_ab2)
                    lock = getattr(self, '_counters_lock', None)
                    if lock is not None:
                        with lock:
                            self._ws3_answer_block_v2_count = getattr(self, '_ws3_answer_block_v2_count', 0) + 1
            except (AnswerBlockV2ValidationError, OSError, ValueError) as exc:
                code = getattr(exc, 'code', type(exc).__name__)
                _audit.info('LIO_ANSWER_BLOCK_V2_SKIPPED run_id=%s code=%s', binding.run_id, code)
        run.event('text_delta', final_text)
        if run.model_calls:
            self._record_save_proof(run, locale)
        if channel == 'program' and route.intent.key in BUILT_IN_PROGRAMS and route.intent.key not in self._programs:
            # Built-in program replies (`about_lio`) read no prior turn or version; drop notes taken during pre-route load.
            from cj_message.lio_context_given import clear_notes
            clear_notes(run.binding.run_id)
        self._record_given(run)
        self._record_memory(run)
        # As the old answer path ends: the memory extraction of this traveler message is sent before the RUN completes
        # and published after. A fixed program reply (who are you) carries none, as in the old chain. Nor does a turn
        # whose answer the supplier withheld for its content: the old chain's RUN ends unknown there and extracts
        # nothing, and a message refused for its content is not one to learn from (#2814 review, ninth round).
        filtered = any(call.get('kind') == 'model' and call.get('finish') == 'content_filter'
                       for call in result.trace.get('calls', ()))
        # Use the final gate decision: a fixed-only refusal must not call a model through extraction either (#2990).
        gate = result.trace.get('gate', {})
        memory = getattr(worker, 'lio_memory', None)
        publish = None
        if (memory is not None and channel != 'program' and not filtered and not skip_memory_extract
                and getattr(worker, 'lio_no_memory_extract', None) != binding.run_id
                and not gate.get('notice') and gate.get('risk') != 'decline'):
            from cj_agent.worker import ModelMaskFailed
            try:
                publish = memory.extract(worker, binding)
            except ModelMaskFailed:
                if gate.get('risk') != 'emergency':
                    raise
                # This safety reply was fully checked and written. The extraction failed and cannot publish.
                _audit.warning('LIO_MASK_BLOCKED run_id=%s phase=memory_after_safety', binding.run_id)
        run.event('completed')
        if publish is not None:
            publish()
        self._log(binding, result.trace.get('outcome', 'answered'), route.intent.key)
        return result

    def _record_memory(self, run):
        """The two records the old answer path writes for the Memory it handed its model (worker.py): the ids shown as
        used (#2001) and the ids given, an empty list when none (#2643). A turn that handed none records none given."""
        from cj_agent.worker import _NEVER_SWALLOWED
        worker = run.worker
        captured = getattr(worker, 'memory_run', None)
        if captured is None:
            return
        guard = getattr(worker, 'memory_given', None)
        handed = bool(run.memory) and guard is not False
        try:
            from cj_memory.titles import used_effect
            from cj_message.lio_plan_memory import kept_item
            used = None
            if handed:
                used = used_effect(captured) if guard is None else used_effect(captured, keep=kept_item)
            if used is not None:
                run.event('effect_committed', used)
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            _audit.info('LIO_MEMORY_USED_UNAVAILABLE run_id=%s error=%s', run.binding.run_id, type(error).__name__)
        partial = False
        try:
            from cj_memory.given import INCOMPLETE_EFFECT, given_effect, split_effects
            from cj_message.lio_plan_memory import kept_item
            if not handed:
                record = given_effect(captured, given=False)
            else:
                record = given_effect(captured) if guard is None else given_effect(captured, keep=kept_item)
            if record is not None:
                for index, chunk in enumerate(split_effects(record)):
                    try:
                        run.event('effect_committed', chunk)
                    except _NEVER_SWALLOWED:
                        raise
                    except Exception as error:
                        if index:
                            partial = True
                            run.event('effect_committed', INCOMPLETE_EFFECT)
                            _audit.warning('LIO_MEMORY_GIVEN_PARTIAL run_id=%s chunk=%d error=%s',
                                           run.binding.run_id, index, type(error).__name__)
                            break
                        raise
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            if partial:
                raise
            _audit.info('LIO_MEMORY_GIVEN_UNAVAILABLE run_id=%s error=%s', run.binding.run_id, type(error).__name__)

    def _record_save_proof(self, run, locale):
        """#2626 Part 2, as the old answer path writes it (worker.py): which "X is saved" sentences of the finished answer
        no saved item this RUN was given supports, as positions in the RUN's whole text. Nothing until that part
        (#3362, cj_message.lio_memory_save_proof) is on main, and nothing while its switch is off."""
        from cj_agent.worker import _NEVER_SWALLOWED
        worker = run.worker
        text = getattr(run.state, 'text', '')
        if locale is None or not text.strip() or getattr(worker, 'memory_run', None) is None:
            return
        try:
            try:
                from cj_message.lio_memory_save_proof import saved_texts, unproved_effect
            except ModuleNotFoundError as absent:
                if absent.name != 'cj_message.lio_memory_save_proof':
                    raise
                return
            status = worker.lio_memory_status
            texts = saved_texts(run.memory) if status in ('saved', 'empty') else None
            record = unproved_effect(text, status, texts)
            if record is not None:
                run.event('effect_committed', record)
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            _audit.info('LIO_MEMORY_SAVE_PROOF_UNAVAILABLE run_id=%s error=%s', run.binding.run_id, type(error).__name__)

    def _record_given(self, run):
        """P-3 follow-up (#2643): which earlier originals and replies this answer's models were handed, written with
        the answer as the worker writes it for the old answer path (this chain completes the RUN itself, so the
        worker's own write is never reached). Nothing unless the worker began the record (CJ_LIO_MEMORY_MASK on).
        `memory`: whether this RUN has a Memory run, as the worker says it for the old answer path. A failure never touches the answer: that reply then keeps the rule before records."""
        from cj_agent.worker import _NEVER_SWALLOWED
        from cj_memory.given import mask_enabled
        if not mask_enabled():
            return
        partial = False
        try:
            from cj_message.lio_context_given import incomplete_effect, split_effects, take
            record = take(run.binding.run_id, memory=getattr(run.worker, 'memory_run', None) is not None)
            if record is not None:
                for index, chunk in enumerate(split_effects(record)):
                    try:
                        run.event('effect_committed', chunk)
                    except _NEVER_SWALLOWED:
                        raise
                    except Exception as error:
                        if index:
                            partial = True
                            run.event('effect_committed', incomplete_effect(record))
                            _audit.warning('LIO_CONTEXT_GIVEN_PARTIAL run_id=%s chunk=%d error=%s',
                                           run.binding.run_id, index, type(error).__name__)
                            break
                        raise
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            if partial:
                raise
            _audit.info('LIO_CONTEXT_GIVEN_UNAVAILABLE run_id=%s error=%s', run.binding.run_id, type(error).__name__)

    def _city(self, run, term):
        """Only a single candidate confirmed by the registered lookup may reach the tools."""
        from cj_agent.provider import ProviderFailed, ProviderUnknown
        from .lio_city import CityReference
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
