"""One validated cumulative fact flow; no defaults and no model write capability."""
from dataclasses import dataclass,replace
import json
import re
from typing import Literal
from pydantic import ConfigDict,Field,ValidationError
from cj_agent.lio_intake_flow_schema import FlowIntake
from cj_agent.lio_intake_optional_schema import OptionalIntake
from cj_agent.lio_intake_flat_schema import DTO,City
from cj_needs.domain import InvalidInput,decode
from .lio_sourced_intake import parse_sourced,BookingSourceUnclear
from .lio_positive_trip import destination_query,known_city_term
from .lio_planning_grounding import FIXED as _FIXED_MARK,NUMBER,NUMBERS,OPEN_PLAN,PLAN_REQUEST
from .lio_national_intake import ZONE_LITERAL,_clock_zone_marker

CORE=('start_date','duration_days','party_size')
_CHONGQING_CITY_ANSWER=re.compile(r'^\s*(?:去)?(?P<city>重庆|Chongqing)(?:,\s*China)?[。.!！]',re.I)
_UNKNOWN_HOTEL_SITE=re.compile(r'酒店名称和位置尚未确定[。！]?|(?:the )?hotel name and location are (?:not known yet|unknown)\.?',re.I)
_SAME_MEETUP_LOCK=re.compile(r';\s*keep it unchanged(?:[.!](?=\s|$)|\s*\Z)',re.I)
_EXPLICIT_START_TOMORROW=re.compile(r'(?:从明天开始|明天起|\b(?:starting|start|from) tomorrow)\Z',re.I)
_CITY_DURATION_PHRASE=re.compile(
    rf'\s*(?:(?:我|我们)?(?:想|要)?去(?P<zh>[\u4e00-\u9fff]+?)(?:玩|逛)(?:{NUMBER})[天日]'
    rf"|(?:I|we) (?:want|would like) to spend (?:{NUMBER}) days? in (?P<en>[\w'-]+))[。.!！]?\s*",re.I)
_SHORT_PLAN=re.compile(
    rf'(?:(?:请|麻烦)?(?:帮|给|为)(?:我们|我))?\s*(?:规划|安排)\s*(?:{NUMBER})\s*天'
    rf'|(?:(?:could|can|would) you\s+|please\s+)?(?:help (?:me|us) (?:to )?)?plan\s+(?:{NUMBER})\s+days?',re.I)
_DATE_REVISION=re.compile(
    r'日期|改期|改天|改[成为到]|出发|启程|起程|到达|抵达|返程|提前|推迟|延期|另选|换一天|取消|之前那天|原来那天'
    r'|\b(?:actually|instead|dates?|start(?:ing)?|depart\w*|arriv\w*|reschedul\w*|'
    r'postpon\w*|delay\w*|earlier|later|(?:previous|old) (?:day|time))\b',re.I)
_TRAVEL_ENDPOINT=re.compile(r'到达|抵达|起飞|落地|返程|\b(?:arriv\w*|depart\w*|flight|train|land(?:s|ing|ed)?)\b',re.I)
_META_REQUEST=re.compile(r'^\s*(?:(?:请帮我|请|帮我)?(?:(?:把|将)[^。！？!?\n]{0,40})?(?:翻译|复述|改写|引用)|'
    r'(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:help(?: (?:me|us))?(?: to)?\s+)?'
    r'(?:translate|rephrase|paraphrase|repeat|quote)\b|how (?:do|would) (?:you|I) say\b|'
    r'(?:例如|示例|举例|假设|假如|如果|他说|她说|有人说)|'
    r'\b(?:for example|suppose|assuming|if|(?:he|she|they|someone) (?:said|says))\b)',re.I)
_META_SUFFIX=re.compile(r'^\s*(?:这(?:句|段)(?:话|内容)?|该句)?\s*(?:怎么|如何|怎样)(?:翻译|复述|改写|引用)',re.I)
_SOURCE_BREAK=re.compile(r'[。！？!?；;\n]|\.(?=\s+[A-Z]|$)|\b(?:but|however)\b|但是|不过|而是',re.I)
_SELF_FACT=re.compile(r'^\s*(?:(?:and|but)\s+)?(?:(?:I|we)\s+(?:actually\s+)?(?:start|depart|leave|arrive|are|will|plan|have)\b|'
    r'(?:我(?:们)?|本次行程)(?:实际|确定|将|会|要|计划|从|是|有|共|一共))',re.I)
_META_TASK_WORD=re.compile(r'翻译|复述|改写|引用|\b(?:translat\w*|rephras\w*|paraphras\w*|repeat\w*|quot\w*)\b',re.I)


def _quoted_data_spans(text):
    pairs={'“':'”','「':'」','『':'』','‘':'’'};stack=[];spans=[];start=0
    for index,char in enumerate(text):
        if char in ("'",'’')and index>0 and index+1<len(text)and text[index-1].isalnum()and text[index+1].isalnum():continue
        if index>0 and text[index-1]=='\\'and char in ('"',"'",*pairs,*pairs.values()):continue
        if stack and char==stack[-1]:
            stack.pop()
            if not stack:spans.append((start,index+1))
        elif char in pairs or char in ('"',"'"):
            if not stack:start=index
            stack.append(pairs.get(char,char))
    if stack:spans.append((start,len(text)))
    return tuple(spans)


def _nonplanning_fact_source(text,quote):
    """Classify the cited span's task scope, not the whole message's first task.

    Translation data remains dialogue; later affirmative traveler facts remain
    data even in the same original. The schema/literal source validators run
    first, and no value or locator is repaired here.
    """
    spans=_quoted_data_spans(text)
    stripped=text.strip().rstrip('。.!！').strip()
    if any(text[start:end]==stripped for start,end in spans):return True
    breaks=tuple(part for part in _SOURCE_BREAK.finditer(text)
        if not any(start<=part.start()<end for start,end in spans))
    for found in re.finditer(re.escape(quote),text):
        before=[part.end()for part in breaks if part.end()<=found.start()]
        after=[part.start()for part in breaks if part.start()>=found.end()]
        start=before[-1]if before else 0;end=after[0]if after else len(text)
        if _META_REQUEST.search(text[start:found.end()]):
            # A quoted task object has ended. A separate explicit first-person
            # assertion after its separator is not part of that quoted task.
            ended=[right for left,right in spans if start<=left and right<=found.start()
                and _META_REQUEST.fullmatch(text[start:left].strip().rstrip(':：').strip())]
            declaration=''if not ended else text[ended[-1]:found.end()].lstrip(' ,，')
            if not (_SELF_FACT.search(declaration)and not _META_TASK_WORD.search(declaration)):
                return True
        for left,right in spans:
            if not left<=found.start()or not found.end()<=right:continue
            prefixes=re.split(r'[,，]',text[start:left])
            suffix=text[right:end].lstrip(' ,，:：')
            if (any(_META_REQUEST.search(prefix)for prefix in prefixes)or
                    _META_REQUEST.search(suffix)or _META_SUFFIX.search(suffix)):return True
    return False


# Presence check only, never a date extractor or a default. The original
# compiler independently checks exact ISO/relative dates against their day.
DATE_EVIDENCE=re.compile(r'\d{4}[-/年]\d{1,2}|[0-9一二三四五六七八九十]+月|[0-9]+[日号]|'
    r'今天|明天|后天|周|星期|[0-9一二三四五六七八九十]+天[后之]|'
    r"\b(?:today|tomorrow|tonight|yesterday|next|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b|\b[0-9]+[/-][0-9]+\b|\bin [a-z0-9 -]+ days?\b",re.I)


@dataclass(frozen=True)
class ReadOnlyPlanningQuestion:
    reply:str


@dataclass
class ReadOnlyPlanningData:
    """Validated dialogue DATA, separate from the execution projection.

    No NEEDS fields, planning root, grant or publisher belongs to this view.
    Known-nonplanning and failed originals may inform a read-only answer;
    meta/quoted task data is still withheld after the original source checks.
    """
    city:dict|None=None
    duration_days:int|None=None
    start_date:dict|None=None
    arrival_date:dict|None=None
    departure_date:dict|None=None
    sources:dict|None=None
    facts:dict|None=None


class _MissingDurationQuestion(DTO):
    # A control-only view. Source/unknown metadata is not accepted as facts;
    # the executable DTO and compiler below retain their original checks.
    model_config=ConfigDict(strict=True,extra='ignore',frozen=True)
    version:Literal['LIO-planning-intake.8']
    intent:Literal['plan','save','consult','discuss']
    reply:str=Field(min_length=1,max_length=12000)
    question_fields:list[Literal['duration_days']]=Field(min_length=1,max_length=1)
    current_source_index:int=Field(ge=0,le=0)
    planning_request_index:int|None=Field(ge=0,le=0)
    city:City
    duration_days:None
    start_date:None
    party_size:None
    publication_hold:None
    needs_tools:bool
    fixed_items:list=Field(max_length=0)
    extra_fields:dict=Field(max_length=0)
    extra_unknown_fields:list=Field(max_length=0)
    extra_uncertain_fields:dict=Field(max_length=0)
    unresolved:list=Field(max_length=0)
    long_term_requests:list=Field(max_length=0)


def _missing_duration_question(value,turns,refs,message_id,previous,schema,*,validated_plan=False):
    if (schema is not OptionalIntake or previous is not None or refs or len(turns)!=1
            or type(value)is not dict or value.keys()!=OptionalIntake.model_fields.keys()):
        return None
    try:control=_MissingDurationQuestion.model_validate(value)
    except ValidationError:return None
    # A plan-labelled city question can leave its future planning root unset.
    # This still retains only literal city DATA and grants no execution; the
    # later complete intake must supply its own validated planning root.
    if control.planning_request_index is None and (not validated_plan or control.intent!='plan'):return None
    text=turns[0].text;city=control.city
    if (city.source_index!=0 or not city.query.strip()or not city.quote.strip()
            or city.quote not in text or city.query not in city.quote):return None
    query=re.escape(city.query)
    direct=(re.fullmatch(r'\s*(?:(?:请|麻烦)\s*)?(?:(?:帮|给|为)(?:我|我们)\s*)?'
        r'(?:规划|安排|设计)\s*'+query+r'\s*的?(?:行程|旅行|旅游)\s*[。.!！?？]*',text,re.I)
        or re.fullmatch(r'\s*(?:please\s+)?(?:plan|organize|create)\s+'
        r'(?:(?:(?:a|my|our|the)\s+)?(?:trip|itinerary)\s+(?:to|in|for)\s+)?'+query+
        r'(?:\s+(?:trip|itinerary))?\s*[.?!]*',text,re.I))
    literal=destination_query(text,city.query)
    if (direct is None and literal is None)or not control.reply.strip():return None
    try:reply_bytes=control.reply.encode('utf-8')
    except UnicodeError:return None
    if len(reply_bytes)>12000:return None
    # Only the literal query is retained, never proposed province/name or any
    # ignored execution metadata. Actual city resolution remains a later tool.
    fact=dict(value=dict(query=literal if literal is not None else city.query,normalized_name=None,province=None,source_index=0,quote=city.quote),
              sources=[dict(message_id=message_id,quote=city.quote)])
    return ReadOnlyPlanningQuestion(control.reply),['duration_days'],{'city':fact}

def _rebind(ref,turns,offset):
    """Undo a Memory-slot count in one {source_index,quote} locator (#994).

    The quote stays the evidence: after the shift it must still be an exact
    span of that original traveler message, so Memory/system text never becomes
    a source. Any other wrong locator is not repaired and is rejected as before.
    """
    index,quote=ref.get('source_index'),ref.get('quote')
    if type(index)is not int or type(quote)is not str or not quote:return 0
    if 0<=index<len(turns)and quote in turns[index].text:return 0
    shifted=index-offset
    if 0<=shifted<len(turns)and quote in turns[shifted].text:
        ref['source_index']=shifted;return 1
    return 0


def rebind_sources(value,turns,*,memory_offset=0):
    """Correct Memory-shifted source locators before validation.

    memory_offset is the number of code-owned Memory user slots sent before the
    original traveler messages; the model may count them as traveler messages.
    Returns how many locators changed. Without Memory nothing is changed.
    """
    if type(value)is not dict or memory_offset<=0:return 0
    changed=0
    def walk(node):
        nonlocal changed
        if type(node)is dict:
            if 'source_index'in node and 'quote'in node:changed+=_rebind(node,turns,memory_offset)
            for child in node.values():walk(child)
        elif type(node)is list:
            for child in node:walk(child)
    walk(value)
    if memory_offset:
        for key in ('current_source_index','planning_request_index'):
            index=value.get(key)
            if type(index)is int and index>=len(turns)and 0<=index-memory_offset<len(turns):
                value[key]=index-memory_offset;changed+=1
    return changed


def schema_detail(error,schema):
    """Code-owned field/type names of a schema failure; never model values."""
    names=set(schema.model_fields)
    return ','.join(sorted({str(item['loc'][0])+':'+str(item['type'])for item in error.errors()
                            if item.get('loc')and item['loc'][0]in names})[:8])


def _fact_snapshot(data,source_ids,blocked=()):
    snapshot={}
    for field in ('city',*CORE):
        item=data[field]
        if item is None or field in blocked:continue
        sources=([dict(source_index=item['source_index'],quote=item['quote'])]if field=='city'else
                 [ref for ref in data['field_sources']if ref['field']==field])
        snapshot[field]=dict(value=item,sources=[dict(message_id=source_ids[ref['source_index']],quote=ref['quote'])for ref in sources])
    return snapshot


def _date_reopened(text):
    return DATE_EVIDENCE.search(text) is not None or _DATE_REVISION.search(text) is not None


def _require_current_city_continuation_dates(intake, previous, turns):
    if (previous is None or intake.city is None or intake.intent not in ('plan','save')
            or previous.get('status') not in ('needs_city','needs_details')
            or previous.get('authority') not in ('plan','save') or 'city' in previous.get('facts',{})):
        return
    latest=max((index for index,turn in enumerate(turns)if _date_reopened(turn.text)),default=0)
    for field in ('start_date','arrival.date','departure.date'):
        sources=intake.sources.get(field,())
        if sources and all(ref['source_index']<latest for ref in sources):
            raise InvalidInput('trip date source precedes the latest original date instruction')


def _explicit_trip_start_quote(text, city=None):
    # Restore only a start phrase attached to the original planning request.
    # A date elsewhere in the message cannot source this trip's start.
    boundary=_SOURCE_BREAK.search(text)
    first_clause=text.strip()
    if boundary is not None:
        rest=text[boundary.end():].strip()
        if boundary[0].isalpha()or (city is None and rest)or _date_reopened(rest):return None
        first_clause=text[:boundary.start()].strip()
    start=_EXPLICIT_START_TOMORROW.search(first_clause)
    if start is None or text.count(start[0])!=1:return None
    request=first_clause[:start.start()].rstrip(' ,，')
    if city is not None and known_city_term(city):
        request=re.sub(r'\b'+re.escape(city)+r'\s+(?=(?:trip|itinerary|visit)\Z)', '',request,flags=re.I)
    if OPEN_PLAN.fullmatch(request)or _SHORT_PLAN.fullmatch(request):return start[0]
    return None


def _continue_trip_start_quote(text):
    boundary=_SOURCE_BREAK.search(text)
    first=text if boundary is None else text[:boundary.start()]
    rest='' if boundary is None else text[boundary.end():]
    start=_EXPLICIT_START_TOMORROW.fullmatch(first.strip())
    if start is not None and not _date_reopened(rest):return start[0]
    return None


def _normalize_city_phrase(city,turns):
    if city is None or city['source_index']>=len(turns):return
    text=turns[city['source_index']].text
    if city['query']!=city['quote'] or city['quote'].strip()!=text.strip():return
    match=_CITY_DURATION_PHRASE.fullmatch(text)
    if match is None:return
    name=match['zh'] or match['en']
    if known_city_term(name):city.update(query=name,quote=name)


_WHEN_WHERE=('start_date','start_time','start_timezone','start_place','end_date','end_time','end_timezone','end_place')
# Anything that says an item is fixed, booked or timed keeps it out of the wish rule (red-line review of #2123: the shared FIXED words are
# narrow, so 「已经订好票」「booked」 and a clock or date in the quote are added here; a larger set only drops fewer items).
_FIXED_HINT=re.compile(r'订好|订了|买好|买了|已定|定好|锁定|固定|'
                       # #2124: arranged by someone else, a tour, a team event
                       r'约好|说好|已安排|已经安排|已经安排好|安排好了|团队|团建|团体|'
                       r'booked|confirmed|fixed|locked|arranged|tour group|group tour|'
                       # paid, signed up, a slot, a session, a meeting (red-line review of #2125)
                       r'付了|已付|交了|定金|订金|押金|paid|deposit|报了名|signed up|名额|\bslot|搞定|会议|meeting|'
                       r'上午场|下午场|晚场|'
                       # bought, paid, ordered, appointment (third review round)
                       r'付过|已支付|订单|已约|约了|预留|订上|订到|买到|到手|核销|入场券|purchas|bought|\bpass\b|scheduled|all set|'
                       # the word-only round (statement 2026-11-28: no number rule, a number would also keep 「2天」 of a whole-sentence quote)
                       r'开馆|opening time|'
                       r'已经确认|已确认|确认了|落实|敲定|定下来|办好|留了位|留好|留位|掏了钱|secured|settled|registered|enrolled|rsvp|got entry|on the list|invited|受邀|comped|'
                       # a clock or a date written another way: 「at 9」「nine am」「12/1」「十二月一号」「Dec 1」
                       r'\bat\s+[0-9]{1,2}\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s*(?:am|pm|a\.m\.|p\.m\.)|'
                       r'[0-9]{1,2}\s+in\s+the\s+(?:morning|afternoon|evening)|[0-9]{1,2}\s*/\s*[0-9]{1,2}\b|'
                       r'[一二三四五六七八九十]{1,3}\s*月\s*[一二三四五六七八九十]{0,3}\s*[日号]|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*[0-9]{1,2}\b|'
                       r'[0-9]{1,2}\s*[:：点时]|[0-9]{1,2}\s*(?:am|pm)\b|[0-9]{4}[-/.][0-9]{1,2}[-/.][0-9]{1,2}|[0-9]{1,2}\s*月\s*[0-9]{1,2}\s*[日号]|'
                       # clocks spelled out: 「下午两点」「早上八点半」「十点」, noon, o'clock
                       r'[一二三四五六七八九十两]{1,3}\s*[点时]|\bnoon\b|midnight|o.?clock|中午|正午|午夜',re.I)
# #2126 (red-line review of #2125, P2): the words below are also how a traveler ASKS for something. In a whole-sentence quote
# 「需要预约吗」「能帮我订票吗」「要不要包车」「should I book tickets?」 kept a sightseeing wish and the plan stopped to ask about it.
# They keep an item only from a clause that does not ask or request; the completion forms above (「已经订好」「booked」, a clock,
# a date) keep it from anywhere, question or not, so a booking mentioned next to a question is still kept.
_REQUEST_HINT=re.compile(r'订票|订位|订房|预订|预约|预定|(?<!还没)(?<!没)(?<!未)(?<!不)确定|票|门票|跟团|参团|导游|领队|讲解员|包车|接送|'
                         r'付款|支付|买单|下单|报名|登记|reserv|booking|ticket|payment|appointment|charter|admission|guide',re.I)
# Day and date words and `order`: these keep an item only from the item's own clause (a clause that names it), and only
# when that clause does not ask; 「明天出发，第一天故宫」 says nothing fixed about 故宫. 「in order to」 is not an order.
_CLAUSE_HINT=re.compile(r'周[一二三四五六日天末]|星期|礼拜|周末|下周|本周|明天|后天|今天|下个月|下月|明年|春节|国庆|元旦|中秋|五一|月底|今晚|傍晚|'
                        r'today|tomorrow|weekend|next month|christmas|new year|end of month|tonight|dawn|'
                        r'monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|june|july|august|september|october|november|december|'
                        r'(?<!in )\border',re.I)
# Only an unmistakable question or request makes a clause ask (#2126 item 1; narrowed after Opus reviews of #2400): a question
# mark or 吗, a choice question (要不要, 能不能), or a request form glued to a booking verb (想预约, 订一下, 怎么买, and 帮我订 at
# the start of the clause with no 的/了/过 after it; 不/没 想/需要 is a statement). A question word or a request word anywhere else
# is left alone, so a statement such as 「导游会告诉我们在哪里集合」「导游现场帮我们买票」「接送需要提前确认」 keeps its item
# exactly as on main. Requests outside these forms
# (「建议包车去长城」「告诉我怎么订」) are kept as on main too: the conservative side.
_BOOK=r'(?:预约|预订|预定|订|买|包车|跟团|参团|报名)'
_ASKING=re.compile(r'吗|？|\?|要不要|需不需要|用不用|能不能|可不可以|该不该|'
                   r'(?<![不没])(?:想|打算|需要)\s*(?:先|提前|去|再)?\s*(?:'+_BOOK+r'|(?:请|找)(?:个|一个|位|一位)?导游)|'
                   r'(?:预约|预订|预定|订|买)一下(?![午子])|(?:怎么|如何|哪里|哪儿|在哪)\s*'+_BOOK+'|'
                   r'^\s*(?:请|麻烦你?|你|您|能|可以|再|顺便|也|先)?\s*帮我们?\s*(?:'+_BOOK+r'|安排|找|请)(?![^，,。；;！!\n]*[的了过])|'
                   r'^\s*(?:should|shall|do|does|can|could|would|will|is|are)\s+(?:i|we|you|they|it|there)\b|'
                   r'\b(?:help me|can you|could you|can i|can we|do i need|do we need|should i|should we)\b|'
                   r'\b(?:want to|wanna|would like to|need to|planning to|thinking of|please)\s+(?:book|reserve|buy|hire|order|arrange|join|'
                   r'get\s+(?:(?:us|me)\s+)?(?:a|an|the|some|two|three|four|[0-9]+)?\s*(?:tickets?|guides?|tours?|reservations?|cars?|drivers?|transfers?|passes))\b',re.I)
# A clause asks only through its own sentence: 「Our guide meets us at the gate. Should we bring passports?」 still keeps the guide.
# Only for asking: which clause names the item stays as before, so 「Saturday. Palace Museum」 keeps its day.
_SENTENCE=re.compile(r'(?<=\.)(?=\s+[A-Z])')


def _asks(clause):
    return _ASKING.search(clause) is not None


# Not at a colon: 「周六：故宫」 is one clause, the day heads the item's own words.
_CLAUSE_END=re.compile(r'(?<=[，,。；;！!？?\n])')


def _fixed_hint(item):
    """True when the item's quote or label says it is fixed, booked or timed: a completion form anywhere; a booking or payment
    word in a clause that does not ask or request; a day word, `order` or `guide` in the item's own clause that does not ask."""
    quote,label=str(item.get('quote')),str(item.get('label'))
    if _FIXED_HINT.search(quote+' '+label):
        return True
    clauses=[clause for clause in _CLAUSE_END.split(quote)if clause.strip()]
    name=re.sub(r'[（(][^）)]*[）)]','',label).strip().casefold()
    own=[index for index,clause in enumerate(clauses)if name and name in clause.casefold()]or range(len(clauses))
    for index,clause in enumerate([*clauses,label]):
        for sentence in _SENTENCE.split(clause):
            if _asks(sentence):
                continue
            if _REQUEST_HINT.search(sentence)or((index in own or index==len(clauses))and _CLAUSE_HINT.search(sentence)):
                return True
    return False


def _booking_mark(item):
    """`b`/`i`/`c` (the schema's booking enum) from the booking evidence parse_flow's dump carries under its alias, or `N`."""
    evidence=item.get('booking_evidence')
    status=evidence.get('status')if type(evidence)is dict else item.get('booking_status')
    return status[:1]if type(status)is str and status else'N'


def fixed_items_structure(items):
    """Structure only, never the traveler's words: one short token per fixed item with code-owned values: kind (schema literal),
    locked (T/F/N), booking status initial (the schema's enum), the NAMES of the date, clock, zone and place fields that are set,
    how many later details, the length of its quote and label, whether a fixed word matched, how many unknown and uncertain
    fields, and whether the wish rule would drop it. For the Hong Kong v2 retest of 2026-11-28, whose intake output is not kept."""
    rows=[]
    for item in items:
        if type(item)is not dict:rows.append('?');continue
        text=str(item.get('quote'))+' '+str(item.get('label'))
        when=[key for key in _WHEN_WHERE if not key.endswith('place')and item.get(key)is not None]
        where=[key for key in('start_place','end_place')if item.get(key)is not None]
        rows.append('%s|lock=%s|book=%s|when=%s|where=%s|detail=%d|q=%d|l=%d|mark=%d|hint=%d|unk=%d|unc=%d|wish=%d'%(
            item.get('kind'),{True:'T',False:'F',None:'N'}.get(item.get('locked'),'?'),_booking_mark(item),','.join(when)or'-',
            ','.join(where)or'-',len(item.get('detail_refs')or()),len(str(item.get('quote'))),len(str(item.get('label'))),
            int(_FIXED_MARK.search(text)is not None),int(_fixed_hint(item)),len(item.get('unknown_fields')or()),
            len(item.get('uncertain_fields')or{}),_drop_wish_items([dict(item)])))
    return rows


def _drop_wish_items(items):
    """A sightseeing wish is not a fixed arrangement. Hong Kong run 869c104a (v2, 2026-11-28): 「第一天故宫和景山，第二天颐和园」 came
    back as `intent` items and the plan stopped to ask for their participants, dates and clocks. An item is dropped, as if it had
    not been provided, only when nothing in it says it is fixed: kind `intent`, not locked, no booking status, no date, clock,
    zone or place, no later detail, and neither its quote nor its label carries a 「fixed / booked / locked」 word. Anything else
    keeps its normal handling. Returns the number dropped."""
    def wish(item):
        return (type(item)is dict and item.get('kind')=='intent' and item.get('locked')is not True and item.get('booking_status')is None and item.get('booking_evidence')is None
                and not item.get('detail_refs')and all(item.get(key)is None for key in _WHEN_WHERE)
                and not _FIXED_MARK.search(str(item.get('quote'))+' '+str(item.get('label')))
                and not _fixed_hint(item))
    kept=[item for item in items if not wish(item)]
    dropped=len(items)-len(kept)
    items[:]=kept
    return dropped


def _drop_unknown_known_fixed_values(items):
    """CJ_LIO_FIXED_PARTIAL_SAVE (the caller passes lenient_fixed only for its accounts): a fixed item value the model ALSO
    declared unknown or uncertain is dropped, never kept. Without this the whole intake is refused ("unknown flat fact cannot
    also be known", Hong Kong v3 plan3 2026-12-02 05:00). Dropping invents nothing: the item becomes incomplete and partial
    save names it in the follow-up instead of locking it. Returns how many values were dropped."""
    from cj_agent.lio_intake_flat_schema import FIXED_VALUES
    count=0
    for item in items:
        declared=set(item.get('unknown_fields')or())|set(item.get('uncertain_fields')or{})
        for path in FIXED_VALUES:
            # The flow output carries the booking value as booking_evidence; the declaration names it booking_status.
            key='booking_evidence' if path=='booking_status' and 'booking_status' not in item else path
            if path in declared and item.get(key) is not None:
                item[key]=None;count+=1
    return count


def _normalize_optional_fixed_items(items,turns):
    paths=('start_place','end_place')
    endpoints=tuple(edge+'_'+part for edge in ('start','end') for part in ('date','time','timezone','place'))
    meetup_sources={item['source_index']for item in items if item['locked'] is True
        and item['start_time'] is not None and item['end_time'] is not None
        and re.fullmatch(r'hotel meetup|酒店集合',item['label'],re.I)}
    items[:]=[item for item in items if not (
        item['kind']=='hotel' and item['source_index']in meetup_sources and item['source_index']<len(turns)
        and item['locked'] is False and item['booking_evidence']is None and not item['detail_refs']
        and all(item[path]is None for path in endpoints)
        and sorted(item['unknown_fields'])==sorted(paths)
        and item['uncertain_fields']=={'name_and_location':item['quote']}
        and _UNKNOWN_HOTEL_SITE.fullmatch(item['quote']) and _UNKNOWN_HOTEL_SITE.fullmatch(item['label'])
        and item['quote'] in turns[item['source_index']].text)]
    original_zone=any(ZONE_LITERAL.search(turn.text)or _clock_zone_marker(turn.text)for turn in turns)
    for item in items:
        for edge in ('start','end'):
            path=edge+'_time'
            value=item[path]
            if value is not None and re.fullmatch(r'[0-9]{2}:[0-9]{2}:00',value):
                item[path]=value[:5]
        unknown=item['unknown_fields']
        uncertain=item['uncertain_fields']
        if item['source_index']>=len(turns):continue
        text=turns[item['source_index']].text
        hotel=item['kind']=='hotel' or re.fullmatch(r'hotel meetup|酒店集合',item['label'],re.I)
        if hotel and not original_zone:
            for path in ('start_timezone','end_timezone'):
                if item[path] is None and unknown.count(path)<=1 and uncertain.get(path)in (
                        None,'timezone not stated in original message'):
                    if path in unknown:unknown.remove(path)
                    uncertain.pop(path,None)
        aliases=uncertain.keys()&{'place','hotel_location'}
        alias=next(iter(aliases))if len(aliases)==1 else None
        note=uncertain.get(alias)
        if (hotel and note and _UNKNOWN_HOTEL_SITE.fullmatch(note)
                and note.casefold()in text.casefold()
                and all((item[path] is None or item[path].casefold()in ('hotel','the hotel','酒店'))
                        and path not in unknown and path not in uncertain for path in paths)):
            del uncertain[alias]
            unknown.extend(paths)
            for path in paths:item[path]=None
        if hotel and all(item[path] is None for path in paths):
            # A standalone missing hotel name carries no values to bind to
            # the fixed clock or reservation.
            item['detail_refs']=[ref for ref in item['detail_refs']if not (
                ref['source_index']==item['source_index'] and ref['quote'] in text
                and _UNKNOWN_HOTEL_SITE.fullmatch(ref['quote']))]
        quote=item['quote']
        if (hotel and item['locked'] is False and 'locked' not in unknown and 'locked' not in uncertain
                and text.count(quote)==1):
            inside=_SAME_MEETUP_LOCK.search(quote)
            ending=_SAME_MEETUP_LOCK.match(text,text.index(quote)+len(quote))
            if ending or inside and inside.end()==len(quote):
                if ending:item['quote']+=ending[0]
                item['locked']=True


def _drop_unsourced_hotel_endpoint_aliases(data,turns):
    if not data['fixed_items'] or any(_TRAVEL_ENDPOINT.search(turn.text) for turn in turns):return
    for edge in ('arrival','departure'):
        key=edge+'.location'
        note=data['extra_uncertain_fields'].get(key)
        if (edge in data['extra_fields'] and data['extra_unknown_fields'].count(key)==1
                and note and _UNKNOWN_HOTEL_SITE.fullmatch(note)
                and any(note.casefold()in turn.text.casefold()for turn in turns)
                and not any(ref['field'].startswith(edge+'.')for ref in data['field_sources'])
                and not any(path.startswith(edge+'.') and path!=key
                            for path in (*data['extra_uncertain_fields'],*data['extra_unknown_fields']))):
            del data['extra_fields'][edge],data['extra_uncertain_fields'][key]
            data['extra_unknown_fields'].remove(key)


_OPTIONAL_FACTS=('start_date','party_size')


def _drop_empty_field_sources(value):
    """Drop the field_sources references that cannot be evidence, before the schema sees them. Two Hong Kong runs of 2026-11-28
    lost a whole plan to them: an empty quote (`field_sources:string_too_short`) and the string "null" quoted for a start date
    that was itself null (`field_source_binding`). Dropped: an empty or blank quote; for a date or party size, any reference
    to a fact that is absent (whatever it quotes: an absent fact has no evidence) and a quote that is not a string. A date or
    party size left with a value but no evidence is then unknown (optional by design), never kept without a source.
    A date or party size that HAS a value and a quote that is not the traveler's words is still refused whole, as before:
    invented evidence for a value is not repaired and not silently trusted. Required facts (city, duration) keep their normal
    checks. Returns the number dropped."""
    refs=value.get('field_sources')if type(value)is dict else None
    if type(refs)is not list:return 0
    def unusable(ref):
        if type(ref)is not dict:return False
        quote,field=ref.get('quote'),ref.get('field')
        if type(quote)is str and not quote.strip():return True
        return field in _OPTIONAL_FACTS and(value.get(field)is None or type(quote)is not str)
    kept=[ref for ref in refs if not unusable(ref)]
    dropped=len(refs)-len(kept)
    if not dropped:return 0
    value['field_sources']=kept
    sourced={ref.get('field')for ref in kept if type(ref)is dict}
    unknown=value.get('unknown_fields')
    for field in _OPTIONAL_FACTS:
        if value.get(field)is not None and field not in sourced:
            value[field]=None
            if type(unknown)is list and field not in unknown:unknown.append(field)
    return dropped


def _drop_blank_city(value,saved):
    """A mid-planning question gets `city` filled with blank text now and then (#2901, #2807 L2: city:string_too_short),
    which refused the whole intake and skipped the planning branch and its mid-planning answer. Only for a question (consult
    or discuss, no planning request) whose city names no other place is it read as no city: a blank city on a request to
    plan, or one naming a city other than the saved one, is still refused (#3006 review: it published the old city).
    Returns True if dropped."""
    city=value.get('city')if type(value)is dict else None
    if type(city)is not dict or value.get('intent')not in('consult','discuss')or value.get('planning_request_index')is not None:
        return False
    query,quote=city.get('query'),city.get('quote')
    def blank(v):return v is None or(type(v)is str and not v.strip())
    if not(blank(query)or blank(quote)):return False
    if not blank(query):
        stored=((saved or{}).get('city')or{}).get('value')or{}
        if type(query)is not str or query!=stored.get('query'):return False
    value['city']=None
    return True


# A trip length is restored only from a message with exactly ONE day-count-like span, and only when that span is plainly the
# length of the trip being planned (red-line review of #2112: a list of exclusions cannot be closed, so this is a whitelist).
# Anything else (a second count, a range, a half day, a negation, a visa or jet-lag or "next 3 days", an ordinal 「第3天」)
# is left to the normal refusal.
_ZH_NUMBER_CHARS='零〇一二两三四五六七八九十百'
_NUM=r'[0-9]{1,3}|[一二两三四五六七八九十]|one|two|three|four|five|six|seven|eight|nine|ten'
_LOOSE_SPAN=re.compile(r'(?<![第每])(?:(?P<n>'+_NUM+r')\s*天|(?P<n2>[一二两三四五六七八九十])\s*日|(?P<n3>[0-9]{1,3})\s*日(?=游))|\b(?P<m>'+_NUM+r')(?:\s+|-)days?\b',re.I)
_ZH_BEFORE=re.compile(r'(?:玩|游|待|逛|住|共|共计|一共|总共|行程|规划|安排|旅行|旅游|计划|排)\s*$')
_ZH_AFTER=re.compile(r'\s*(?:天|日)\s*(?:(?:的|之)\s*)?(?:行程|旅行|旅游|游|之旅|攻略|计划|路线)|\s*日游|\s*(?:天|日)\s*[0-9一二两三四五六七八九十]\s*(?:夜|晚)')
_EN_BEFORE=re.compile(r'\b(?:for|spend|spending|stay|staying|plan|planning|visit|visiting)\s+(?:a\s+|an\s+)?$',re.I)
_EN_AFTER=re.compile(r'(?:\s+|-)days?\s+(?:trip|itinerary|tour|visit|vacation|holiday|getaway|stay|journey)\b',re.I)
_BAD_BEFORE=re.compile(r'(?:[0-9.．~～\-–—到至或和与、'+_ZH_NUMBER_CHARS+r']|第|每|前|近|上|头|首|末|后|这|不是|不要|不想|不用|别|没有|没|无|过去的?|最近|未来|接下来的?|'
                       r'\b(?:not|no|never|without|dont|don\'t|in|within|after|over|last|past|first|next|every|each|about|around|under|only)|'
                       r'\bto|\bor|\band)\s*$',re.I)
_BAD_AFTER=re.compile(r'\s*(?:[.．][0-9]|半|多|余|来|左右|上下|以?内|之?[后前]|以[后前]|[~～\-–—到至或和与、][0-9一二两三四五六七八九十]|'
                      r'(?:ago|later|left|remaining|from|before|after|earlier|to|or|and|in advance|in total|a row)\b)',re.I)


# Second red-line round: the whitelist above says what a trip length looks like, not whose trip it is. So the message itself must
# be a plan request (the existing request grammar, or 「去…玩N天」), and the clause that holds the count must not be negated, past,
# somebody else's, or about something that is not a trip (meeting, visa, quarantine, budget...). Leftovers are refused as before.
_ZH_REQUEST=re.compile(r'\s*(?:我想|我要|我们想|我们要|想|要)?去[^，,。.！!？?；;]{1,16}?玩\s*(?:'+_NUM+r')\s*天',re.I)
_CLAUSE_BREAK=re.compile(r'[，,。.！!？?；;:：\n]|\bbut\b|\bthen\b|\band\b|但是?|可是|不过|然后',re.I)
_CLAUSE_VETO=re.compile(
    r'不是|不想|不要|不去|不能|不用|不行|不会|不可|不再|别去|别玩|别安排|别规划|没有|没法|没能|无法|未能|勿|取消|算了|上次|去年|前年|以前|从前|曾经|昨天|前天|'
    r'朋友|同事|家人|亲戚|他们|她们|别人|老板|客户|孩子|爸妈|父母|'
    r'会议|开会|出差|上班|值班|班|隔离|签证|转机|预算|费用|价格|酒店|住宿|机票|航班|工作|培训|考试|学习|休假|请假|'
    r"\b(?:not|no|never|neither|nor|without|cancel\w*|forget|last|previous\w*|ago|friend|friends|colleague\w*|boss|client\w*|"
    r"meeting\w*|work|working|conference|business|quarantine|isolation|visa|layover|budget|cost|price|hotel|flight|training|exam|"
    r"he|she|they|his|her|their|don'?t|doesn'?t|didn'?t|won'?t|can'?t|cannot|wouldn'?t|shouldn'?t|couldn'?t)\b",re.I)


def _clause_of(text,start,end):
    left=max((m.end()for m in _CLAUSE_BREAK.finditer(text[:start])),default=0)
    right=next((start+m.start()for m in _CLAUSE_BREAK.finditer(text[start:])if start+m.start()>=end),len(text))
    return text[left:right]


_ZH_REQ_HEAD=r'(?:请|麻烦)?\s*(?:(?:帮|给|为)(?:我们|我)\s*)?(?:规划|安排|设计|做)\s*(?:一下|一个|个|一份|一趟|一次)?\s*'
_EN_REQ_HEAD=(r'(?:(?:can|could|would) you\s+|please\s+)?(?:help (?:me|us) (?:to )?)?(?:plan|planning|organize|create|build|make)\s+'
              r'(?:a\s+|an\s+|the\s+|my\s+|our\s+)?')


def _request_forms(city):
    """What may stand between the start of the clause and the count: the request words and the destination of THIS plan, nothing
    else (fourth review round: a count after anything else in the clause is somebody else's stay, a leg, or another city)."""
    where=re.escape(city.strip())if type(city)is str and city.strip()else None
    zh_city='(?:'+where+r'\s*)?(?:的\s*)?'if where else''
    forms=[re.compile(_ZH_REQ_HEAD+zh_city+r'\Z'),
           re.compile(r'(?:我想|我要|我们想|我们要|想|要)?去\s*'+where+r'\s*玩\s*\Z')if where else None,
           re.compile(_EN_REQ_HEAD+(r'(?:(?:trip|visit|itinerary)\s+(?:to|in|for)\s+'+where+r'\s*(?:for\s+)?|'+where+r'\s+(?:for\s+)?)?'if where else'')+r'\Z',re.I)]
    return [form for form in forms if form is not None]


def _duration_count(match):
    number=match[match.lastgroup]
    return int(number)if number.isdecimal()else NUMBERS.get(number.casefold())


def _duration_quote(text,days,city=None):
    """The one exact span of `text` that states `days` as the length of the trip, or None. See the rules above."""
    loose=list(_LOOSE_SPAN.finditer(text))
    if len(loose)!=1:return None
    match=loose[0]
    if _duration_count(match)!=days:return None
    before,tail=text[:match.start()],text[match.end(match.lastgroup):]
    if _BAD_BEFORE.search(before[-10:])or _BAD_AFTER.match(text[match.end():match.end()+12]):return None
    if text.strip().strip('，,。.！!？? ')==match[0].strip():return match[0]       # the whole message is just the answer 「三天」
    clause=_clause_of(text,match.start(),match.end())
    if _CLAUSE_VETO.search(clause):return None
    head=clause[:clause.index(match[0])]
    if not any(form.match(head)for form in _request_forms(city)):return None
    # after the count: a trip noun, or (「去成都玩三天」) nothing more, or English "days in <city>"
    if _ZH_AFTER.match(tail)or _EN_AFTER.match(tail)or re.match(r'\s*$',clause[clause.index(match[0])+len(match[0]):]):return match[0]
    where=re.escape(city.strip())if type(city)is str and city.strip()else None
    if where and re.match(r'(?:\s+|-)days?\s+in\s+'+where+r'\b',tail,re.I):return match[0]
    return None


def _missing_duration(text,city):
    """A missing value needs a complete request. A matching clause alone can precede a retraction."""
    # Only a code-owned city term may stand for the destination in the request grammar.
    # A verbatim model span like 北京不打算玩 would otherwise hide the denial before 三天.
    if type(city)is not str or not known_city_term(city):return None
    request=text.strip().rstrip('。.!！').strip()
    match=_LOOSE_SPAN.search(request)
    if not match or _clause_of(request,match.start(),match.end())!=request:return None
    count=_duration_count(match)
    if count is None or not 1<=count<=366:return None
    # A bare 日 can be a date. Do not accept unconsumed text after a trip noun or destination.
    head,rest=request[:match.start()],request[match.end():]
    tail=request[match.end(match.lastgroup):]
    if match[0].endswith('日')and not rest.startswith('游'):return None
    if city in head and not any(form.match(head)for form in _request_forms(None)):
        if not rest or _ZH_AFTER.fullmatch(tail)or _EN_AFTER.fullmatch(tail):return count
    elif match['m'] and re.fullmatch(r'\s+(?:(?:trip|itinerary|tour)\s+to|in)\s+'+re.escape(city),rest,re.I):
        return count
    return None


def _one_day_quote(text,city):
    """The words that state a one-day plan with no number in them (「a full day」「一整天」, #3325), or None. The WHOLE message
    must be that request for this city: anything before, between or after it leaves the length missing."""
    if type(city)is not str or not known_city_term(city):return None
    where=re.escape(city)
    match=re.fullmatch(
        r'(?:(?:can|could|would) you\s+|please\s+)?(?:help (?:me|us) (?:to )?)?(?:plan|make|create|build|organize|put together)\s+'
        r'(?:(?:me|us)\s+)?(?P<en>(?:a|one)\s+(?:(?:full|whole|single)\s+)?day)\s+(?:in|trip\s+to)\s+'+where+
        r'(?:\s+for\s+(?:me|us))?(?:,?\s*please)?\s*[.!?]*'
        r'|(?:请|麻烦)?\s*(?:(?:帮|给|为)(?:我们|我)\s*)?(?:规划|安排|设计|做)\s*(?:一下\s*)?'
        r'(?:'+where+r'\s*(?:的\s*)?(?P<zh_after>一整天|整整一天)|(?P<zh_before>一整天|整整一天)\s*(?:的\s*)?'+where+r')'
        r'\s*(?:(?:的\s*)?(?:行程|路线))?[。.!！?？]*',text.strip(),re.I)
    if match is None:return None
    return match['en']or match['zh_after']or match['zh_before']


def _restore_duration_source(value,turns):
    """Only the latest traveler message may supply the missing fact or source."""
    if not turns:return 0
    days=value.get('duration_days')
    refs=value.get('field_sources')
    if type(refs)is not list or any(type(ref)is dict and ref.get('field')=='duration_days'for ref in refs):return 0
    index=len(turns)-1
    text=turns[index].text
    city=value.get('city')
    query=city.get('query')if type(city)is dict else None
    if days is None:
        if ('duration_days'not in value or value.get('intent')!='plan' or value.get('publication_hold')is not None
                or value.get('planning_request_index')!=index or type(city)is not dict or city.get('source_index')!=index):return 0
        days=_missing_duration(text,query)
    one_day=_one_day_quote(text,query)if days is None or days==1 else None
    if one_day is not None:days=1
    if type(days)is not int:return 0
    quote=one_day if one_day is not None else _duration_quote(text,days,query)
    if quote is None:return 0
    if value['duration_days']is None:value['duration_days']=days
    refs.append(dict(field='duration_days',source_index=index,quote=quote))
    return 1


def _apply_clarified_days(value,turns,link):
    """CJ_LIO_CLARIFICATION_LINK (#3222): the traveler's whole latest message is the answer to the days question Lio just
    asked (`cj_api.lio_clarification_link`). Only a MISSING length is filled, from that message and nothing else; a value
    the model gave, or any source for it, stays as it is. It creates no planning grant: the intent and the request index are
    the model's own, and only a plan the traveler already asked for can use the length."""
    if link is None or not turns or type(value)is not dict:return 0
    refs=value.get('field_sources')
    if (type(refs)is not list or value.get('duration_days')is not None or value.get('intent')!='plan'
            or value.get('publication_hold')is not None or any(type(ref)is dict and ref.get('field')=='duration_days'for ref in refs)):
        return 0
    index=len(turns)-1
    # The model already used this message for another field (a bare 5 given as the party): one answer, one field.
    if any(type(ref)is dict and ref.get('source_index')==index for ref in refs):return 0
    if (type(link.value)is not int or isinstance(link.value,bool)or not 1<=link.value<=366
            or link.quote not in turns[index].text or turns[index].text.strip()!=link.quote):return 0
    value['duration_days']=link.value
    refs.append(dict(field='duration_days',source_index=index,quote=link.quote))
    return 1


def parse_flow(raw,turns,refs,message_id,previous,*,schema=FlowIntake,memory_offset=0,read_only=None,lenient_fixed=False,
               clarified_days=None):
    value=decode(raw.encode() if type(raw)is str else raw)
    emptied=_drop_empty_field_sources(value)
    rebound=rebind_sources(value,turns,memory_offset=memory_offset)
    missing=type(value)is dict and value.get('duration_days')is None
    restored=_restore_duration_source(value,turns)if emptied or missing else 0
    if _apply_clarified_days(value,turns,clarified_days):
        import logging
        logging.getLogger('cj_usage.audit').info('LIO_CLARIFICATION_LINKED message_id=%s field=duration_days',message_id)
    if emptied or restored:
        import logging
        event='LIO_INTAKE_EMPTY_SOURCE_DROPPED'if emptied else'LIO_INTAKE_DURATION_RESTORED'
        logging.getLogger('cj_usage.audit').info('%s message_id=%s count=%s duration_restored=%s duration_value_restored=%s',
            event,message_id,emptied,restored,restored if missing else 0)
    if _drop_blank_city(value,None if previous is None else previous.get('facts')):
        import logging
        logging.getLogger('cj_usage.audit').info('LIO_INTAKE_BLANK_CITY_DROPPED message_id=%s',message_id)
    if rebound:
        import logging
        logging.getLogger('cj_usage.audit').info('LIO_INTAKE_SOURCE_REBOUND message_id=%s count=%s',message_id,rebound)
    question=_missing_duration_question(value,turns,refs,message_id,previous,schema)
    if question is not None:return question
    try:dto=schema.model_validate(value)
    except ValidationError as failure:
        error=InvalidInput('exact unified planning facts required')
        error.detail=schema_detail(failure,schema)
        raise error from None
    data=dto.model_dump(by_alias=True,exclude_unset=True)
    intent=data['intent'];questions=data.pop('question_fields');hold=data.pop('publication_hold');request_index=data.pop('planning_request_index')
    if request_index is not None and request_index>=len(turns):raise InvalidInput('intake must bind the complete latest request')
    if hold is not None and (hold['source_index']>=len(turns)or hold['quote']not in turns[hold['source_index']].text):
        raise InvalidInput('field quote is not in the original message')
    source_ids=[ref['message_id']for ref in refs]+[message_id]
    # The stored context is scoped to the same conversation/generation. Reuse
    # only facts whose original MESSAGE is still present and checked by context.
    # The normal source/compiler boundary checks restored values and quotes too.
    saved={}if previous is None else previous.get('facts',{})
    if dto.version=='LIO-planning-intake.8':
        # Both markers encode absence for an unsourced optional party size.
        # Retain UNKNOWN without copying the model's redundant note into NEEDS.
        # A value, source, previous known count or any other duplicate still
        # goes through the original observation validation.
        unknown=data['unknown_fields']
        party_note=data['uncertain_fields'].get('party_size')
        if (data['party_size'] is None and 'party_size'in unknown and 'party_size' not in saved
                and not any(ref['field']=='party_size' for ref in data['field_sources'])):
            if data['duration_days'] is None and questions==['duration_days']:
                while unknown.count('party_size')>1:unknown.remove('party_size')
            if unknown.count('party_size')==1 and party_note and party_note.strip()and len(party_note.encode())<=4096:
                del data['uncertain_fields']['party_size']
        # A duration clarification may repeat the absence marker for a
        # separately sourced date. Keep the original date validator.
        if (data['duration_days'] is None and questions==['duration_days'] and data['start_date'] is not None
                and 'start_date' not in data['uncertain_fields']
                and any(ref['field']=='start_date'for ref in data['field_sources'])):
            unknown[:]=[field for field in unknown if field!='start_date']
        if data['fixed_items']:
            import logging
            logging.getLogger('cj_usage.audit').info('LIO_INTAKE_FIXED_ITEMS message_id=%s count=%s items=%s',message_id,
                len(data['fixed_items']),';'.join(fixed_items_structure(data['fixed_items'])))
        wishes=_drop_wish_items(data['fixed_items'])
        if wishes:
            import logging
            logging.getLogger('cj_usage.audit').info('LIO_INTAKE_WISH_ITEMS_DROPPED message_id=%s count=%s',message_id,wishes)
        # After the wish rule (Opus review of #2234): a value the model contradicted must not turn a locked item into a wish.
        if lenient_fixed:
            dropped=_drop_unknown_known_fixed_values(data['fixed_items'])
            if dropped:
                import logging
                logging.getLogger('cj_usage.audit').info('LIO_INTAKE_FIXED_UNKNOWN_KNOWN_DROPPED message_id=%s count=%s',message_id,dropped)
        _normalize_optional_fixed_items(data['fixed_items'],turns)
        _drop_unsourced_hotel_endpoint_aliases(data,turns)
        _normalize_city_phrase(data['city'],turns)
        if (previous is not None and previous.get('status')=='plan_preview'
                and previous.get('authority') in ('plan','save') and 'city' in saved
                and request_index is not None and request_index<len(turns)-1 and intent=='plan'
                and data['city'] is None and data['start_date'] is not None
                and not any(ref['field']=='start_date'for ref in data['field_sources'])):
            quote=_continue_trip_start_quote(turns[-1].text)
            if quote is not None:
                data['field_sources'].append(dict(field='start_date',source_index=len(turns)-1,quote=quote))
        if (previous is None and request_index==0 and intent=='plan' and data['start_date'] is not None
                and not any(ref['field']=='start_date'for ref in data['field_sources'])):
            city=data['city']
            quote=_explicit_trip_start_quote(turns[0].text,city['query']if city is not None else None)
            if quote is not None:
                data['field_sources'].append(dict(field='start_date',source_index=0,quote=quote))
        # Historical snapshots may predate the task-scope filter. Reuse only
        # affirmative source spans; returning an unchanged cache must not keep
        # translated facts alive after the execution projection withheld them.
        saved={field:fact for field,fact in saved.items()if not any(
            ref['message_id']in source_ids and _nonplanning_fact_source(
                turns[source_ids.index(ref['message_id'])].text,ref['quote'])for ref in fact['sources'])}
        duration=saved.get('duration_days')
        city_answer=_CHONGQING_CITY_ANSWER.match(turns[-1].text)
        if (city_answer and previous is not None and previous.get('status') in ('needs_city','needs_details')
                and previous.get('authority') in ('plan','save') and intent=='plan' and 'city' not in saved
                and duration is not None and duration['value']==data['duration_days']):
            name=city_answer['city']
            if data['city'] is None:
                data['city']=dict(query=name,normalized_name=None,province=None,source_index=len(turns)-1,quote=name)
            if data['start_date'] is not None and not any(ref['field']=='start_date'for ref in data['field_sources']):
                source_indexes={source_ids.index(ref['message_id'])for ref in duration['sources']
                                if ref['message_id']in source_ids[:-1]}
                if len(source_indexes)==1:
                    source_index=source_indexes.pop()
                    quote=_explicit_trip_start_quote(turns[source_index].text)
                    if quote is not None:
                        data['field_sources'].append(dict(field='start_date',source_index=source_index,quote=quote))
    city=data['city'];old_city=saved.get('city')
    same_city=(city is None or old_city is None or
        city['query'].casefold()==old_city['value']['query'].casefold()and
        (city['province']is None or old_city['value']['province']is None or city['province']==old_city['value']['province']))
    for field in ('city',*CORE):
        if field=='start_date'and not same_city:continue
        old=saved.get(field)
        if data[field]is not None or old is None or field in data['unknown_fields'] or field in data['uncertain_fields']:continue
        if any(ref['message_id']not in source_ids for ref in old['sources']):continue
        sources=[dict(source_index=source_ids.index(ref['message_id']),quote=ref['quote'])for ref in old['sources']]
        if field=='city':
            data[field]=dict(old['value'],source_index=sources[0]['source_index'],quote=sources[0]['quote'])
        else:
            data[field]=old['value']
            data['field_sources']=[ref for ref in data['field_sources']if ref['field']!=field]
            data['field_sources'].extend(dict(field=field,**ref)for ref in sources)
    # Data7 always validates supplied planning facts, even for consult/discuss.
    # The original compiler is reused unchanged; its temporary plan discriminator
    # grants nothing. The host determines authority only from traveler context.
    data.update(version='LIO-planning-intake.6',intent='plan'if intent!='cancel'else'cancel')
    try:intake=parse_sourced(json.dumps(data,ensure_ascii=False),turns,current_dates=dto.version=='LIO-planning-intake.8')
    except BookingSourceUnclear as error:
        error.control=replace(error.control,intent=intent,publication_hold=hold is not None,planning_request_index=request_index)
        raise
    intake=replace(intake,intent=intent,publication_hold=hold is not None,planning_request_index=request_index)
    _require_current_city_continuation_dates(intake,previous,turns)
    if schema is OptionalIntake and intent=='plan'and request_index is None:
        # This null-root variant only reaches the DATA-only question after the
        # complete DTO and original source/compiler checks above have passed.
        question=_missing_duration_question(value,turns,refs,message_id,previous,schema,validated_plan=True)
        if question is not None:return question
    if intent=='cancel':return intake,questions,{}
    # A previously classified ordinary consultation cannot later supply
    # execution facts merely because a model quotes it again on "continue".
    # Validate the received sources first, then withhold these known nonplanning
    # facts. This is a semantic hold, not repair of an invalid source/DTO.
    excluded=set()if previous is None else set(previous.get('nonplanning_message_ids',[]))
    meta_blocked=set();meta_city=False
    if dto.version=='LIO-planning-intake.8':
        # Meta-text remains ordinary dialogue, regardless of its RUN outcome.
        # Its otherwise valid quotes cannot become affirmative planning facts.
        meta_blocked={field for field,sources in intake.sources.items()if any(
            _nonplanning_fact_source(turns[ref['source_index']].text,ref['quote'])for ref in sources)}
        meta_city=intake.city is not None and _nonplanning_fact_source(
            turns[intake.city['source_index']].text,intake.city['quote'])
        if request_index is not None and _nonplanning_fact_source(turns[request_index].text,turns[request_index].text):
            intake=replace(intake,planning_request_index=None)
    if read_only is not None:
        # Only a complete source/compiler-validated result reaches this point.
        # The execution-only exclusions below must not erase human dialogue.
        read_only.city=None if meta_city else intake.city
        read_only.duration_days=None if 'duration_days'in meta_blocked else intake.duration_days
        read_only.start_date=None if 'start_date'in meta_blocked else intake.start_date
        fields=intake.extraction['fields']
        read_only.arrival_date=None if 'arrival.date'in meta_blocked else fields.get('arrival',{}).get('date')
        read_only.departure_date=None if 'departure.date'in meta_blocked else fields.get('departure',{}).get('date')
        read_only.sources={key:refs for key,refs in intake.sources.items()if key not in meta_blocked}
        read_only.facts=_fact_snapshot(data,source_ids,meta_blocked|({'city'}if meta_city else set()))
    # Only a host-produced read-only trip context can retain human DATA from
    # a denied root. The authority checker still sees the full exclusion set;
    # ordinary nonplanning sources and meta/quoted task data stay withheld.
    data_excluded=excluded-(set()if previous is None else set(previous.get('read_only_data_message_ids',[])))
    blocked=meta_blocked|{field for field,sources in intake.sources.items()if any(source_ids[ref['source_index']]in data_excluded for ref in sources)}
    if intake.city is not None and (meta_city or source_ids[intake.city['source_index']]in data_excluded):
        intake=replace(intake,city=None);data['city']=None
    if blocked:
        fields=dict(intake.extraction['fields']);changes={}
        for field in blocked:
            if field=='start_date':changes['start_date']=dict(state='missing');data[field]=None
            elif field=='duration_days':changes['duration_days']=None;data[field]=None
            elif field=='party_size':fields[field]=dict(state='missing');data[field]=None
            elif field.startswith('fixed_items'):fields['fixed_items']=[]
            elif '.'in field:
                root,part=field.split('.',1)
                if root in fields:fields[root]=dict(fields[root],**{part:dict(state='missing')})
            elif field in fields:
                fields[field]=({}if field=='companions'else[]if field in ('temporary_conditions','fixed_items')else dict(state='missing'))
        if any(field.startswith('fixed_items')for field in blocked):blocked.update(field for field in intake.sources if field.startswith('fixed_items'))
        intake=replace(intake,**changes,extraction=dict(intake.extraction,fields=fields),
            sources={field:sources for field,sources in intake.sources.items()if field not in blocked})
    if dto.version!='LIO-planning-intake.8'and data['start_date']is not None and not any(ref['field']=='start_date'and DATE_EVIDENCE.search(ref['quote'])
            for ref in data['field_sources']):
        raise InvalidInput('original trip start source required')
    snapshot=_fact_snapshot(data,source_ids)
    return intake,questions,snapshot if request_index is not None else saved
