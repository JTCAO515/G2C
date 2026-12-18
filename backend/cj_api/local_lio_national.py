"""Nationwide Lio planning intake over original MESSAGE/RUN/NEEDS authorities."""
from dataclasses import asdict,replace
from datetime import datetime,timezone,timedelta
from hashlib import sha256
import json
import logging
import re
from zoneinfo import ZoneInfo

from cj_agent.lio_intake_optional_schema import SYSTEM as FACTS_SYSTEM,OptionalIntake
from cj_message.demo_dialogue import LIO_VERSION, LIO_VERSION_V3
from cj_message.domain import Command,Unavailable
from cj_message.lio_context import answer_prompt,self_description,greeting_reply,CAPABILITY_PATTERN
from cj_message.lio_plan_needs import BOUND_EFFECT
from cj_needs.domain import InvalidInput

from .lio_city import CityReference,forms,_normalize
from .lio_sourced_intake import BookingSourceUnclear
from .lio_positive_trip import destination_query,destination_request,known_city_term,known_destination,supports
from .lio_flow_intake import ReadOnlyPlanningData,ReadOnlyPlanningQuestion,parse_flow,_nonplanning_fact_source,_quoted_data_spans
from .lio_national_intake import continuous_source_start
from .lio_national_intake import Intake,NONPERSISTENT,fields_for,fixed_declarations_complete,fixed_sources_complete,keep_fixed,projection_reason,salvage_fixed,split_fixed,province_evidence,diagnostic_code,StartDateConflict,FixedTimezoneConflict,DateDurationConflict,DateSourceUnclear
from .lio_planning_grounding import PlanningTurn,standalone_question,NUMBER,_number,PLAN_REQUEST,discussion_reply,NONPERSISTENT_SAVE,SAVE_LANGUAGE,SAVE_JOIN,SAVE_ASSENT,WITHDRAWAL
from .local_lio_planning import InvalidDiscussionAnswer,PlanningDetails,register,discuss
from .rejected_intake_capture import capture_rejected_intake
from .lio_fixed_partial import followup_for,partial_save_enabled,strip_fixed_output
from .lio_dialogue_history import dialogue_history_enabled, intake_turns, intake_turns_enabled, traveler_message

class _IntakeCutOff(Exception):
    """The intake output was cut off at its token cap; handled like a rejected intake (#3317)."""


CONTEXT='lio_planning_context.1:'


def _days_asked(binding):
    """CJ_LIO_CLARIFICATION_LINK (#3222): a context stored right before the host asks ONLY "how many days?" names that
    question and the traveler message that raised it. Off, nothing is added and the stored context is what it always was."""
    from .lio_clarification_link import asked_marker,enabled
    return asked_marker(binding.message_id,('duration_days',))if enabled()else {}
CITY='lio_city_resolution.1:'
MAX_TURNS=8
CURRENT_SYSTEM=FACTS_SYSTEM.replace(
    'A short reply to a pending request continues that original request; never replace its source index.',
    'A complete new request, even repeated, uses the latest planning_request_index. Only a short parameter answer keeps the earlier request index.'
).replace(
    # #994 r08: an English bare destination was labelled consult/root=null.
    # Guidance only; the host still requires the model root and the original source.
    '去成都玩三天, 规划北京三日游 and',
    '去成都玩三天 and bare 去成都 / Go to Chengdu (intent plan, root=its index; ask days), and')
_DURATION_QUESTION=re.compile(
    rf'(?:(?P<zh>(?P<zh_number>{NUMBER})[天日])(?:怎么玩|怎么安排)|'
    rf'(?:how (?:should|can) I spend|what (?:can|should) I do (?:in|for))\s+'
    rf'(?P<en>(?P<en_number>{NUMBER})\s+days?))[?？。.!！\s]*',re.I)
_DURATION_REPLY=re.compile(rf'\s*(?:(?P<zh>{NUMBER})\s*[天日]|(?P<en>{NUMBER})\s+days?)[。.!！\s]*',re.I)
_DATED_CITY_QUESTION=re.compile(
    r'\s*(?:我(?:们)?(?P<zh_date>明天)去(?P<zh_city>[\u4e00-\u9fff]+?)[，,]\s*(?:请)?帮(?:我|我们)规划一下'
    r"|(?:I am|I'm|we are|we're) going to (?P<en_city>[\w'-]+) (?P<en_date>tomorrow)\.\s*"
    r'(?:could|can|would) you (?:make|plan|create) an itinerary)[。.!！?？]*\s*',re.I)
_LITERAL_ITINERARY=re.compile(
    rf'\s*(?:(?P<zh_city>[\u4e00-\u9fff]+?)\s*(?P<zh_days>{NUMBER})\s*[日天]游|'
    rf"(?:an?\s+)?(?P<en_days>{NUMBER})(?:\s*-\s*|\s+)days?\s+(?:trip|itinerary|visit)\s+(?:to|in)\s+"
    rf"(?P<en_city>[\w'-]+))[?？。.!！\s]*",re.I)


def literal_duration_question(text):
    """One complete unconditional trip question; no quotation/negation/default."""
    match=_DURATION_QUESTION.fullmatch(text.strip())
    if match is None:return None
    number=_number(match['zh_number']or match['en_number'])
    return (number,match['zh']or match['en'])if number>0 else None


def literal_itinerary(text):
    """Read a bare city and day count for a conversational outline."""
    match=_LITERAL_ITINERARY.fullmatch(text)
    if match is None:return None
    city=match['zh_city']or match['en_city']
    days=_number(match['zh_days']or match['en_days'])
    return (city,days)if days>0 and known_city_term(city)else None

def context_city(previous):
    """The city word of the conversation's last planning context (its `city` fact), or None. Read from what the planning step
    already holds; anything unreadable is simply no city, never an error (#2072)."""
    try:
        city=previous['facts']['city']['value']['query']
        return city if type(city)is str and 0<len(city)<=64 else None
    except (TypeError,KeyError,IndexError):
        return None


def _duration_followup_outline(turns,refs,previous,sequence):
    """Recover a bare duration as read-only data after a completed city question."""
    if (previous is None or previous.get('status')!='needs_details'
            or previous.get('authority')not in ('none','plan')
            or previous.get('authority_barrier_message_id')is not None
            or not refs or refs[-1].get('sequence')!=sequence-1):
        return None
    facts=previous.get('facts',{})
    if facts.keys()!={'city'}:return None
    mid=refs[-1]['message_id']
    if (mid in previous.get('uncompleted_request_message_ids',()) or (
            mid in previous.get('nonplanning_message_ids',())
            and mid not in previous.get('read_only_data_message_ids',()))):
        return None
    fact=facts['city']
    if {ref['message_id']for ref in fact['sources']}!={mid}:return None
    city=known_destination(turns[-2].text)
    if city is None or destination_query(turns[-2].text,fact['value']['query'])!=city:return None
    duration=_DURATION_REPLY.fullmatch(turns[-1].text)
    if duration is None:return None
    days=_number(duration['zh']or duration['en'])
    return (city,days)if days>0 else None


SOURCE_LANGUAGE=(
    ' Evidence ignores reply styling. Copy city.query and all quotes verbatim from indexed originals; '
    'never translate or quote resolved/Memory data. If only adding dates/fixed items, use city:null '
    'to retain the verified prior source. Otherwise Chengdu uses query/quote:"Chengdu", '
    'normalized_name:"成都"; 成都 uses query/quote:"成都". Keep source_index. '
    'Never infer province, party size, hotel location or booking.')

AUTHORITY_BARRIERS=('discussion','cancelled','ready_to_publish','different_destination','different_trip')
# This is a publication gate, not city/date extraction or the intent router.
# A model cannot turn an isolated date/party answer into a fresh save grant.
PUBLICATION_REQUEST=re.compile(r"计划|规划|安排|设计|保存|存到|存入|想去|要去|帮我做|"
    r"\b(?:plan(?:ning)?|save|store|build|create|make|design|organize|put together)\b|"
    r"\b(?:want|would like) to (?:go|visit|travel|spend)\b|"
    r"\b(?:i|we) would like\b[^.!?]{0,120}\b(?:itinerary|trip)\b|"
    r"去[^。！？?!.]{1,80}(?:玩|旅游|旅行|游)|排(?:个|一个|一份)?行程",re.I)

# Only the optional-date flow treats an undecided date as data, not refusal.
# Keep the frozen older intake parsers and every actual no-save/conditional hold.
_UNDECIDED_DATE=re.compile(r'日期.{0,4}(?:未定|没定|待定)|\bdates? (?:are |is )?undecided\b',re.I)
_READONLY_DETAILS=re.compile(r'\s*(?:继续|接着说|具体的?行程(?:呢)?|详细的?行程(?:呢)?|'
    r"continue|what(?: is|'s) (?:the )?(?:detailed )?itinerary|more details)[。.!！?？\s]*",re.I)


# Meta/capability questions are answered by the general model path, never by
# the planning intake. Colloquial forms such as 你能做啥 belong here (#994).
META_QUESTION=re.compile(r'\s*(?:'+CAPABILITY_PATTERN+r'|(?:你是谁|你是什么|我是谁|你了解我什么|你知道我什么|'
    r'who are you|what are you|who am i|what do you know about me))[?？。.!！\s]*',re.I)
DIRECT_ANSWER=re.compile(
    r'\s*(?:你好|您好|嗨|哈喽|谢谢(?:你)?|多谢|再见|拜拜'
    r'|hello|hi(?: there)?|hey(?: there)?|thanks|thank you|(?:good)?bye'
    r'|你能提供什么(?:旅行|旅游)帮助|what travel help can you offer'
    r'|[^,.;?!，。；！？\s]{1,16}是[^,.;?!，。；！？\s]{1,16}的首都吗|[^,.;?!，。；！？\s]{1,16}的首都(?:是哪里|是哪座城市)'
    r'|第一次来中国(?:旅行)?(?:建议|应该|可以)?怎么玩|first time in china[,，]?\s*(?:any tips|any advice)'
    r'|(?:这是我)?第一次来中国[。.!！,，]\s*有什么建议'
    r"|(?:it is|it['’]s) my first (?:visit to|time in) China[.!?,]\s*"
    r'(?:what would you (?:recommend|suggest)|any (?:tips|advice))'
    r')[?？。.!！\s]*',re.I)
ENGLISH_CAPITAL_QUESTION=re.compile(
    r"\s*(?:is [\w .'-]{1,60} the capital|what is the capital) of (?P<country>[\w .'-]{1,60})[?？。.!！\s]*",re.I)
# Country names can contain "and" or periods. Itinerary wording in a following clause goes to planning.
CAPITAL_PLANNING_TAIL=re.compile(
    rf'(?:\.|\s+(?:and|then)\s+).*\b(?:plan(?:ning)?|itinerar(?:y|ies)|trips?|visit|(?:{NUMBER})[- ]+days?)\b',re.I)


_NO_SAVE=re.compile(r"\bno\s+(?:saving|storing|publishing)\b|不保存|不存档",re.I)
_WRITE=re.compile(SAVE_LANGUAGE.pattern+r'|存(?:下|到|档)?',re.I)
_DENIAL=re.compile(r"\b(?:no|not|never|without)\b|n't\b|不要|不用|不必|无需|不想|不可|不能|别|勿|禁止|不",re.I)
# Stops inside a paired aside (including "e.g.") cannot sever a refusal.
# Keep its contents: the aside can itself contain a withdrawal.
_ASIDE=re.compile(r'\([^()]*\)|（[^（）]*）|——?[^—]+——?|––?[^–]+––?')
_ASIDE_OR_STOP=re.compile(r'(?P<aside>'+_ASIDE.pattern+r')|[。！!\n]+|(?<=[?？])|(?<!\.)\.(?!\.)|\Z')
_CLAUSE_END=re.compile(r'[,，:：、；;—–()（）]|\b(?:but|however)\b|但是|不过',re.I)
_APPROVAL=re.compile(r'\b(?:permission|consent(?:ed)?|agreed?|authori[sz](?:ation|ed?)|approval|approved?|confirm(?:ed|ation)?)\b|授权|同意|许可|确认|批准|允许|确定(?=[^。！？,，；;]{0,16}(?:行程|计划))',re.I)
# Match an action, not an English word prefix ("save items") or a noun modifier ("保存的地图").
_SAVE_COMMAND=re.compile(r'(?:'+SAVE_ASSENT.pattern+r')(?![a-z]|的)',re.I)
_TRIP_ACTIVITY=re.compile(r'(?:(?:include|visit|take|ride|go to)\s+|去|坐|乘|参观|安排)\S',re.I)
_DEFERRED_TIME=re.compile(r'\b(?:now|yet|immediately|(?:right|straight) away|at (?:present|(?:this|the) (?:time|moment|point|stage)))\b'
                          r'|^(?:today|tonight|tomorrow)\b|现在|马上|立刻|立即|暂时|目前|今天|明天',re.I)
_BARE_REVERSAL=re.compile(r'(?:ever|yet|now|急|了|[a-z]+ly|(?:马上|现在|自动|直接|再|[帮给替为]我(?:们)?)+)?',re.I)
_SAVE_QUESTION=re.compile(r'\b(?:should|must|can|could|do|did|will)\s+(?:I|we)\b|是否|需要|要不要|吗[？?]',re.I)
_MEDIA_OBJECT=re.compile(
    r'\s*(?:(?:(?:my|our|the|these|those|any|your)\s+)*(?:photos?|pictures?|images?|videos?|files?)\b'
    r'|(?:我的|这些|这张|任何)?(?:照片|图片|相片|视频|文件))(?=\s*(?:$|[。.!！?？,，;；]))',re.I)


def _confirmation_status(before,rest):
    # Identify the subject of a passive status, or the object of a factual
    # confirmation. A determiner alone ("the above") proves neither.
    status=re.match(r'\s*(?:(?:yet|been)\s+)*(?:approved|confirmed)\b',rest,re.I)
    if not status or _WRITE.search(rest):return False
    target=rest[status.end():]
    if _different_object(target):return True
    if _WRITE_OBJECT.search(before+rest) or re.search(r'\b(?:it|this|that|permission|consent|approval)\b',before+rest,re.I):
        return False
    return bool(re.search(r'\b(?:is|was|has|are|were)\s*$',before,re.I))


# #3390 review P2: "Don't forget to save it" asks for the save. Only when the save follows directly.
_REMINDER=re.compile(r"\s*(?:forget(?:\s+to)?|忘了|忘记|忘)\s*",re.I)
# A pronoun or bare demonstrative cannot show the negative concerns something else.
_PRONOUN_CONTENT=re.compile(r"\b(?:it|this|that|these|those|so|one|them|anything|everything)\b|这|那|它",re.I)
# Only a constraint of the trip itself (food, walking, sights, timing of the day) or another booking shows
# the negative concerns something else. Anything outside these stays a refusal ("Not in my account").
_CONSTRAINT_CONTENT=re.compile(
    r"\b(?:eat\w*|drink\w*|spicy|pork|beef|meat|seafood|fish|vegetarian|vegan|alcohol|gluten|nuts?|dair(?:y|ies)|"
    r"walk\w*|climb\w*|stairs|hik\w*|stand\w*|wheelchair|museums?|temples?|parks?|shopping|crowds?|queues?|"
    r"nightlife|bars?|clubs?|early|late|book(?:ed|ing)?|reserved)\b|"
    r"吃|喝|辣|肉|海鲜|素|酒|走路|走太|走远|爬|楼梯|站着|站太久|博物馆|寺|庙|公园|购物|人多|排队|太早|早起|早上|太晚|晚上|晚饭|出门|订(?:好|了)?|预订",re.I)
# Where or how the save is kept is the save itself ("不要上传到网站，保存"), and so is a date bound.
_STORAGE_CONTENT=re.compile(r"\b(?:upload\w*|sync\w*|cloud|account|online|server|device|phone|locally|local)\b"
                            r"|网站|网上|账号|账户|上传|同步|云端|云|本地|本机|手机|设备|早于|晚于",re.I)
# Nor can an undecided traveler ("I haven't decided, save it").
_UNDECIDED_CONTENT=re.compile(r"\b(?:decid\w*|sure|ready|certain|settled|made up)\b|决定|想好|确定|拿定",re.I)


# "不用问我，直接保存": waiving the question is itself the go-ahead. Only a whole clause is removed.
_WAIVER=re.compile(r"(?:\b(?:there's\s+)?no need to|\bdon't need to|\byou needn't|不用|无需|不必)\s*(?:再|先)?\s*(?:ask(?:ing)?\s+(?:me|us)|check(?:ing)?\s+with\s+(?:me|us)|问我(?:们)?|询问我(?:们)?)\s*(?:first|again)?\s*(?=[,，;；。.!！]|$)",re.I)
_BARE_TAIL=re.compile(r"\s*(?:(?:it|this|the|my|trip|plan|itinerary|for|me|please|now|anyway|too)\b\s*)*(?:一下)?吧?\s*[。.!！]*\s*",re.I)
_BARE_SAVE=r"(?:"+SAVE_ASSENT.pattern+r")(?:\s+(?:for me|please|now|anyway))?\s*吧?\s*"
_SAVE_AFTER_WAIVER=re.compile(r"[,，;；]\s*(?:(?:just|please|so|then|and)\s+|直接|请|就|那就)*"+_BARE_SAVE+r"(?:[。.!！]+\s*)?",re.I)
_SAVE_BEFORE_WAIVER=re.compile(r"\s*(?:(?:please|just)\s+)?"+_BARE_SAVE+r"[,，;；]\s*",re.I)


def _strip_waivers(text):
    # Remove a waiver only when the rest of its sentence is a bare save command; any
    # other words keep the waiver's own negative ("不用问我，晚点再保存").
    def drop(match):
        before=re.split(r'[。!！?？\n]|(?<!\.)\.(?!\.)',text[:match.start()])[-1]
        after=text[match.end():]
        stop=re.search(r'[。!！?？\n]|(?<!\.)\.(?!\.)',after)
        sentence=after[:stop.end() if stop else len(after)]
        rest=after[len(sentence):]
        if not before.strip() and _SAVE_AFTER_WAIVER.fullmatch(sentence):return ' '
        if _SAVE_BEFORE_WAIVER.fullmatch(before) and re.fullmatch(r'\s*[。.!！]*\s*',sentence):return ' '
        return match[0]
    return _WAIVER.sub(drop,text)


_COMMAND_LEAD=re.compile(r"\s*(?:(?:and|but|so|then|just|please)\s+)*|\s*(?:但是?|不过|那就|就|请|直接|先)?\s*",re.I)


def _unrelated_negative(denial,tail,boundary,command):
    # Only before an explicit save command: a negative with its own object
    # (a constraint or another booking), in its own clause, does not refuse the save.
    if _REMINDER.fullmatch(tail):
        # "别忘了保存前告诉我" still asks first: the reminder covers a bare save only.
        return _BARE_TAIL.fullmatch(command.string[command.end():]) is not None
    if not boundary or boundary[0] not in ',，;；':return False
    # The save must follow as its own instruction, not as the rest of the refused one ("不要在后台，或本机，保存").
    if not _COMMAND_LEAD.fullmatch(tail[boundary.end():]):return False
    content=tail[:boundary.start()].strip()
    if not re.search(r'[a-z]{3,}|[\u4e00-\u9fff]',content,re.I) or _PRONOUN_CONTENT.search(content):return False
    if not (_CONSTRAINT_CONTENT.search(content) or _OTHER_OBJECT.match(content) or _TRIP_ACTIVITY.match(content)):
        return False
    # The save itself must be bare: "I don't eat pork, save it tomorrow" keeps its condition.
    if _STORAGE_CONTENT.search(content) or not _BARE_TAIL.fullmatch(command.string[command.end():]):return False
    return not any(pattern.search(content) for pattern in (
        _WRITE,_APPROVAL,_ASK_USER,_PERMISSION_REQUEST,_ORDER,_DEFERRED_TIME,_WITHHELD,_WRITE_OBJECT,_UNDECIDED_CONTENT))


def _negates_write(prefix,command):
    # A separator by itself does not end a refusal. Only discount a negative
    # with its own object before an independent instruction.
    if not _DENIAL.search(prefix):return False
    plan_command=command and any(PLAN_REQUEST.match(c) for c in _CLAUSE_END.split(prefix))
    for denial in _DENIAL.finditer(prefix):
        tail=prefix[denial.end():]
        boundary=_CLAUSE_END.search(tail)
        separate=boundary and boundary[0] in ',，;；'
        if separate and _confirmation_status(prefix[:denial.start()],tail[:boundary.start()]):continue
        if _APPROVAL.search(tail):return True
        if boundary:
            action=tail[:boundary.start()].strip()
            if action=='拍照' or _MEDIA_OBJECT.search(action):continue
        if not plan_command:
            if command and _unrelated_negative(denial,tail,boundary,command):continue
            return True
        join=SAVE_JOIN.search(tail)
        end=join or boundary
        if not end:return True
        content=tail[:end.start()].strip()
        if not content or _WRITE.search(content):return True
        word=denial[0].casefold()
        if word=='without' or word=='no' and re.search(r'\bwith\s+$',prefix[:denial.start()],re.I):
            continue
        # A negated activity with its own object ends before a parallel
        # command. Its connector can stand on its own or follow punctuation.
        if _TRIP_ACTIVITY.match(content) and (join or separate):continue
        if word=='no' and separate and not re.search(r'\bto$',content,re.I):
            if not SAVE_JOIN.sub('',tail[boundary.end():]).strip():continue
        # A relative clause must describe the requested trip itself.
        # In 把我的行程…保存, the trip is the object of the write.
        if word.startswith('不') and re.match(r'[^把将]+的.*(?:行程|旅行|游|天|路线|计划)',content):
            head=_CLAUSE_END.split(prefix[:denial.start()])[-1]
            if PLAN_REQUEST.match(head+word+content):continue
        return True
    return False


# Keep the condition and its dependent action together. For example,
# hotel confirmation can govern either check-in or saving the itinerary.
_ASK_USER=re.compile(r'\b(?:ask(?:ing)?|check(?:ing)? with|consult(?:ing)?)\s+(?:me|us)\b'
                     r'|(?:询问|问问?|征询)(?:一下|过)?我(?:们)?',re.I)
_PERMISSION_REQUEST=re.compile(
    r'\b(?:ask|get|obtain|seek|request|need|require[sd]?|must have)\b|征[求得]|[取获]得|得到|需要|须经|经过|先跟|先向',re.I)
_ORDER=re.compile(r'\b(?:after|before|prior to|once|when|until|upon|pending|wait (?:until|for)|with (?:my|our))\b'
                  r'|等|待|只有|未经|尚未|还未|还没|没有|方可|(?:之|以)?前|后再',re.I)


# Denial is the default. Only a different, explicit subject or object can
# narrow it. A pronoun, an omitted object or a reason is not such evidence.
_OTHER_MATTER=(r'\b(?:hotels?|rooms?|accommodation|reservations?|bookings?|flights?|trains?|tickets?|visas?|orders?|'
               r'payments?|charges?|ferr(?:y|ies)|airport transfers?|bus(?:es)?|shuttles?)\b'
               r'|酒店|住宿|客房|入住|预订|订单|航班|高铁|火车|渡轮|巴士|票|签证|付款|支付|扣款')
_OTHER_OBJECT=re.compile(
    r'\s*(?:(?:to|of|with)\s+)?(?:(?:my|our|the|a|this|that|these|those)\s+)?'
    r'(?:过|了)?(?:[这那本][次趟份个]?行程[里中]的?)?(?:[这那][个份笔家张次些班]|我的)?(?:[去回返往]程|往返)?(?:'+_OTHER_MATTER+r')',re.I)
_OTHER_SUBJECT=re.compile(
    r'(?:'+_OTHER_MATTER+r")(?:(?:\s+(?:is|was|has|have|are|were)(?:n't)?|\s+(?:not|yet|still|been|being|already))+"
    r'|[都也]?(?:(?:尚|还|暂|仍)?(?:未|没(?:有)?)|不|已|被)+)$',re.I)
_WRITE_OBJECT=re.compile(r'\b(?:trips?|itinerar(?:y|ies)|plans?|proposals?|changes?|arrangements?|requests?|decisions?|choices?|selections?|intentions?|intent|actions?)\b|行程|计划|安排|修改',re.I)
_WITHHELD=re.compile(r"\b(?:neither|nor|refuse|decline|withhold|withheld|deny|denied)\b|未|没|拒绝|撤回",re.I)


# Match modifiers up to the head noun without borrowing it from a reason.
_MODIFIED_OBJECT=re.compile(
    r'\s*(?:(?:my|our|the|an?)\s+(?:(?!(?:to|of|for|with|because|until|and|or)\b)[a-z-]+\s+){1,3}'
    r'|[\u4e00-\u9fff]{1,12}的)(?:'+_OTHER_MATTER+r')',re.I)


_COORDINATOR=re.compile(r'\b(?:or|nor|and|as well as)\b|[&/、]|或(?:者)?|和|以及|与|还有',re.I)
# Inverted clauses carry their own negation. Keep "nor the itinerary"
# and "nor is this itinerary" attached to their shared predicate.
_NOR_PREDICATE=re.compile(r'\bnor\s+\w+\s+(?:I|we|you)\b',re.I)
_ASSENT_CLAUSE=re.compile(
    r"(?:I|we)(?:'ve)?\s+(?:(?:have|do|[a-z]+ly)\s+)*(?:approved?|agreed?|confirm(?:ed)?|consent(?:ed)?|authori[sz]ed?)\b"
    r'|(?:(?:this|that|the|my|our)\s+)?(?:'+_WRITE_OBJECT.pattern+r')\s+'
    r'(?:(?:looks|sounds|seems)\s+(?:good|fine|great|right)|works\s+for\s+(?:me|us)'
    r'|(?:is|has been)\s+(?:approved|confirmed))\b',re.I)
_NOUN_END=re.compile(r'(?:'+_OTHER_MATTER+'|'+_WRITE_OBJECT.pattern+r')$',re.I)
_NOUN_START=re.compile(
    r'\b(?:my|our|your|the|an?|it|this|that|these|those)\b|[这那]'
    r'|(?:[a-z-]+\s+){0,3}(?:'+_OTHER_MATTER+'|'+_WRITE_OBJECT.pattern+r')',re.I)


def _other_noun(target):
    other=_OTHER_OBJECT.match(target)
    if not other:
        if re.search(r'因为|由于|所以',target):return False
        other=_MODIFIED_OBJECT.match(target)
        if not other:
            # A compound ending in 票 is a ticket, not an itinerary.
            return bool(re.fullmatch(r'\s*[\u4e00-\u9fff]{1,12}票(?:的[^，。；]*|[了呢]?)\s*',target)
                        and not _WRITE_OBJECT.search(target))
        if _WRITE_OBJECT.search(other[0]):return False
    # In a booking for this trip, the trip qualifies the booking.
    tail=target[other.end():].strip()
    return not _WRITE_OBJECT.search(tail) or bool(re.fullmatch(
        r'for\s+(?:(?:my|our|the|this|that)\s+)?(?:trip|itinerary|plan)(?:\s+yet)?',tail,re.I))


def _different_object(target):
    # A different object only narrows a denial if all its conjuncts qualify.
    target=re.sub(r'^\s*either\s+', '', target, flags=re.I)
    return all(_other_noun(noun) for noun in _COORDINATOR.split(target))


def _denied_permission(part,approval):
    before=part[:approval.start()]
    denial=_DENIAL.search(before)
    if not (denial or _WITHHELD.search(before)):
        target=part[approval.end():]
        neither=re.match(r'\s+neither\b',target,re.I)
        return bool(neither and not _different_object(target[neither.end():]))
    # A passive itinerary subject still governs the denial even when a
    # following prepositional phrase names transport ("with my flight").
    if _WRITE.search(part) or _WRITE_OBJECT.search(before):return True
    # For a factual confirmation, use the same passive subject / direct
    # noun phrase test as for the write prefix. Never extend this to consent.
    if (denial and approval[0].casefold()=='confirmed'
            and _confirmation_status(part[:denial.start()],part[denial.end():])):return False
    target=part[approval.end():]
    if _different_object(target):return False
    # A passive status can share its predicate with a second subject
    # ("nor is this itinerary", "行程也是").
    if _COORDINATOR.search(target) and _WRITE_OBJECT.search(target):return True
    return not _OTHER_SUBJECT.search(before.rstrip())


def _personal_hold(part,ask,approval):
    # Positive requests to ask first can also leave the action implicit.
    if ask and re.fullmatch(r'(?:\s+for\s+(?:(?:my|our)\s+)?(?:approval|permission|consent|confirmation))?'
                            r'(?:\s+(?:first|please))*|(?:的意见|是否同意|一下)?',part[ask.end():],re.I):
        return True
    if not approval:return False
    before,after=part[:approval.start()],part[approval.end():]
    if re.fullmatch(r'\s+(?:is\s+)?(?:still\s+)?pending',after,re.I):
        return bool(re.search(r'\b(?:my|our)\s+$',before,re.I))
    if not re.search(r"\b(?:(?:my|our)\s+(?:explicit\s+)?|(?:I|we)\s+(?:(?:have|need to)\s+)*"
                     r"|(?:me|us)\s+to\s+)$|我(?:们)?(?:的(?:明确)?)?$",before,re.I):
        return False
    if _different_object(after) or _OTHER_ACTION.match(after):return False
    return bool(_PERMISSION_REQUEST.search(before) or _ORDER.match(before)
                or re.search(r"^(?:please|only)\s+(?:wait|after|when|with)\b|等|待|只有|未经",before,re.I))


_BEFORE_ACTION=re.compile(r'\b(?:before|prior to)\b|[前时]',re.I)
_CONDITION_FIRST=re.compile(r'^(?:only\s+)?(?:after|once|when|upon|until|pending)\b|(?:后|才|再)$',re.I)
# An unfinished time condition can inherit the last action across punctuation.
_DELAY_ONLY=re.compile(r'^(?:(?:please|[a-z]+ly)\s+)*(?:only\s+(?:after|when|once)|wait until)\b'
                       r'|^(?:但|请|要|必须)*等到',re.I)
_DELAYED_APPROVAL=re.compile(r'^(?:once|only with|(?:please\s+)?wait for|(?:after|when|until)\s+(?:I|we|you|my|our))\b'
                             r'|^(?:但|请|要|必须)*等|后(?:再说|才行|才能|才可以|方可)?$',re.I)
_CONSEQUENT=re.compile(r'\b(?:before|prior to|should|may|can|will)\s+|后',re.I)
_OTHER_ACTION=re.compile(
    r"^(?:(?:please|then|[a-z]+ly|(?:I|we|you)(?:'ll| will| can)?)\s+|我们?会|请|再|才|能|可以|之后|以后|后)*"
    r'(?:(?:(?:book|pay|buy|collect|apply)(?:ing)?|check(?:ing)? in|issu(?:e|ing)|purchas(?:e|ing))\b'
    r'|入住|买|订|支付|付款|参观|出发|取|'+_TRIP_ACTIVITY.pattern+r')',re.I)


def _approval_for_write(previous,part,following,prior_write):
    # Check every denial before interpreting a qualifier or an earlier assent.
    if _NOR_PREDICATE.match(part) and _WRITE.search(part):return True
    for approval in _APPROVAL.finditer(part):
        if _denied_permission(part,approval):return True
    ask=_ASK_USER.search(part)
    approval=_APPROVAL.search(part)
    delayed=_DELAY_ONLY.search(part)
    if not (ask or approval or delayed):return False
    if _WRITE.search(part):
        if ask or delayed or _PERMISSION_REQUEST.search(part) or _ORDER.search(part):return True
        after=part[approval.end():]
        write=_WRITE.search(after)
        return bool(re.match(r'\s*(?:之|以|过|一下)?(?:后|前|才|再)',after)
                    or write and re.search(r'[后前才再]',after[:write.start()]))

    # "Before saving, ask me" names the action first. "After I confirm,
    # book the hotel" names it second. Adjacency alone is not a condition.
    if _BEFORE_ACTION.search(previous):return bool(_WRITE.search(previous))
    if following and (delayed or _CONDITION_FIRST.search(part)):
        if _WRITE.search(following):return True
        if _OTHER_ACTION.match(following):return False
    if prior_write and (delayed or _DELAYED_APPROVAL.search(part)):
        return not any(_OTHER_ACTION.match(part[m.end():]) for m in _CONSEQUENT.finditer(part))
    if not (ask or approval) or _BEFORE_ACTION.search(part):return False
    return _personal_hold(part,ask,approval)


# A comma aside may end before the recipient or the possessive, not
# necessarily immediately before "permission" or "授权".
_COMMA_ASIDE=r'[,，][^,，。.!！?？;；\n]+[,，]'
_APPROVAL_ASIDE=re.compile(
    _ASIDE.pattern+r'|(?:(?<=\band)|(?<=\bor)|(?<=\bnor))'+_COMMA_ASIDE+
    '|'+_COMMA_ASIDE+r'(?=[^,，。.!！?？;；\n]*(?:'+_APPROVAL.pattern+r'))',re.I)
_INTERRUPTED_STATUS=re.compile(
    r"(?:\bnot\b|n't\b)(?P<aside>\s*(?:"+_ASIDE.pattern+'|'+_COMMA_ASIDE+r')\s*)'
    r'(?=(?:(?:yet|been)\s+)*(?:confirmed|approved)\b)',re.I)


def _awaits_approval(text):
    # Check each aside independently. Removing one layer reconnects the
    # outer assertion; it must never undo an inner refusal. A modifier can
    # also supply one half of the relationship ("I have (not) approved").
    while _APPROVAL_ASIDE.search(text):
        pieces=[]
        modifiers=[]
        start=0
        first_write=_WRITE.search(text)
        for match in _APPROVAL_ASIDE.finditer(text):
            pieces.append(text[start:match.start()])
            body=match[0].strip('()（）—–,， ')
            if _approval_clauses(body,prior_write=bool(first_write and first_write.start()<match.start())):return True
            negative=bool(_DENIAL.search(body) or _WITHHELD.search(body))
            if negative != bool(_APPROVAL.search(body)) or _COORDINATOR.match(body):
                modifiers.append((len(pieces),body))
            pieces.append(' ')
            start=match.end()
        pieces.append(text[start:])
        text=''.join(pieces)
        if modifiers:
            for index,body in modifiers:pieces[index]=' '+body+' '
            if _approval_clauses(''.join(pieces)):return True
    return _approval_clauses(text)


def _approval_parts(sentence):
    # Whitespace left by a removed aside cannot split a verb from its complement.
    sentence=re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])','', ' '.join(sentence.split()))
    chunks=re.split(r'([,，:：—–()（）…]|\b(?:and|but|however|then)\b|但是|不过|并且|(?='+_NOR_PREDICATE.pattern+r'))',sentence,flags=re.I)
    parts=['']
    for i in range(0,len(chunks),2):
        part=chunks[i].strip()
        if not part:continue
        # Preserve shared noun lists ("flight and itinerary", "room, or
        # this plan") without joining an independent instruction or activity.
        previous=parts[-1]
        if (i and chunks[i-1].lower() in (',','，','and') and not _WRITE.search(previous)
                and not _SAVE_COMMAND.match(part) and not _OTHER_ACTION.match(part)):
            join=_COORDINATOR.match(part)
            noun=part[join.end():].strip() if join else part
            independent=not join and _ASSENT_CLAUSE.match(noun) and not (_DENIAL.search(noun) or _WITHHELD.search(noun))
            if not independent and _NOUN_START.match(noun) and (_NOUN_END.search(previous) or _APPROVAL.search(previous)):
                parts[-1]+=' and '+noun
                continue
        parts.append(part)
    return parts+['']


def _approval_clauses(text,*,prior_write=False):
    for sentence in re.split(r'[;；。.!！?？\n]',text):
        parts=_approval_parts(sentence)
        for i in range(1,len(parts)-1):
            part=parts[i]
            if _approval_for_write(parts[i-1],part,parts[i+1],prior_write):return True
            if _WRITE.search(part):prior_write=True
            elif _OTHER_ACTION.match(part):prior_write=False
    return False


def _withdraws_save(tail):
    # Inspect the rest of the command as well as later clauses. A retraction
    # need not repeat the verb ("save it for me, but not yet").
    # Approval-related matches were scoped by _awaits_approval above.
    if any(not _APPROVAL.search(m[0]) for m in WITHDRAWAL.finditer(tail)):return True
    # A negative immediately before an aside can look like a bare "not".
    # Exempt only an independently confirmed status and keep any refusal inside the aside.
    def status(match):
        if _confirmation_status(tail[:match.start()],tail[match.end():]):
            return match['aside']
        return match[0]
    tail=_INTERRUPTED_STATUS.sub(status,tail)
    for clause in _CLAUSE_END.split(tail):
        for denial in _DENIAL.finditer(clause):
            rest=clause[denial.end():].strip(' -。.!！?？')
            if _BARE_REVERSAL.fullmatch(rest) or re.match(r'(?:until|before)\b',rest,re.I):
                return True
            # Look for the time being refused, not the full wording of the
            # refusal. "Don't visit museums yet" limits an activity instead.
            before=clause[:denial.start()]
            # "Not confirmed yet" was decided above with its subject intact.
            if re.match(r'(?:yet\s+)?(?:been\s+)?confirmed\b',rest,re.I):continue
            if _confirmation_status(before,rest) or re.search(r'\bconfirmation\s+(?:is|was)\s+$',before,re.I):
                continue
            target=SAVE_JOIN.split(rest,maxsplit=1)[0]
            if (denial[0].casefold() not in ('no','without') and _DEFERRED_TIME.search(target)
                    and not _TRIP_ACTIVITY.search(target) and not _MEDIA_OBJECT.search(target)):
                return True
    return False


def _trip_write_refused(text):
    if not _WRITE.search(text):return False
    # Omit quoted examples, keeping an identical instruction outside the quote.
    for start,end in reversed(_quoted_data_spans(text)):
        if (any(pattern.search(text,start,end) for pattern in (_WRITE,_DENIAL,_APPROVAL,_ASK_USER))
                and _nonplanning_fact_source(text,text[start:end])):
            text=text[:start]+' '*(end-start)+text[end:]
    text=_strip_waivers(text)
    # An outstanding approval condition can precede the instruction in
    # its own sentence. Ignore quoted instructions and time/money idioms.
    actions=NONPERSISTENT_SAVE.sub('',text)
    if _WRITE.search(actions) and _awaits_approval(actions):return True
    requested=False
    start=0
    for stop in _ASIDE_OR_STOP.finditer(text):
        if stop['aside']:continue
        sentence=text[start:stop.start()].strip()
        start=stop.end()
        if requested and _withdraws_save(sentence):return True
        for write in _WRITE.finditer(sentence):
            if NONPERSISTENT_SAVE.match(sentence,write.start()):continue
            if write[0]=='存' and _MEDIA_OBJECT.match(sentence,write.end()):continue
            # Match the command head, never require the complement to end here.
            # This can only scope a hold. It does not create a planning root.
            command=_SAVE_COMMAND.match(sentence,write.start())
            if _negates_write(sentence[:write.start()],command):return True
            if command:
                if re.search('[?？]',sentence[write.end():]) and (_DENIAL.search(sentence) or _SAVE_QUESTION.search(sentence)):
                    return True
                if not requested and _withdraws_save(sentence[command.end():]):return True
                requested=True
    return False


def publication_held(text,*,preview=False):
    normalized=text.replace('’',"'")
    # The original holds remain a floor on every write. An unrelated media
    # request may only lift the hold for the read-only itinerary preview.
    if preview:
        normalized=_WRITE.sub(lambda m:' ' if _MEDIA_OBJECT.match(normalized,m.end()) else m[0],normalized)
    return (NONPERSISTENT.search(_UNDECIDED_DATE.sub('',normalized)) is not None
            or _NO_SAVE.search(NONPERSISTENT_SAVE.sub('',normalized)) is not None
            or _trip_write_refused(normalized))


def readonly_plan_requested(text,city):
    """A request for itinerary content, never an execution grant."""
    if (PLAN_REQUEST.match(text)or destination_request(text,city['query'])
            or supports('city',text,city['query'])):return True
    query=re.escape(city['query'])
    zh=rf'(?:去\s*)?{query}\s*(?:玩\s*)?(?:{NUMBER})\s*[天日]\s*(?:豪华)?(?:游|旅行|旅游|行程)?'
    en=(rf'(?:(?:a|an)\s+)?(?:{NUMBER})(?:\s*-\s*|\s+)days?\s+'
        rf'(?:(?:luxury|budget)\s+)?(?:trip|itinerary|visit)\s+(?:to|in)\s+{query}'
        rf'|{query}\s+for\s+(?:{NUMBER})\s+days?'
        rf'|(?:please\s+)?(?:go\s+to|visit)\s+{query}\s+for\s+(?:{NUMBER})\s+days?')
    return re.fullmatch(rf'\s*(?:{zh}|{en})[。.!！\s]*',text,re.I)is not None


# #3325: a verbatim day quote can still be a unit or just one outing.
# Require a local cue. In particular, a day trip can itself be the requested plan.
_EN_OUTING=r'(?:(?:a|(?:a\s+)?(?:one|1))[ -])?(?:(?:full|whole)[ -])?day[ -]trip\b'
_PER_DAY=r'(?:\s+(?:a|per|each)\s+|\s*[/／]\s*)day\b'
_ZH_OUTING=r'[^，。！？、,;；!?\n]{0,12}?(?:一|1)[日天]游'
_EN_OUTING_LIST=rf'(?:(?:\s+to\s+[\w -]{{1,40}}?)?(?:,\s*|\s+and\s+){_EN_OUTING})*'
_ZH_OUTING_LIST=rf'{_ZH_OUTING}(?:(?:和|及|以及|、|还有){_ZH_OUTING})*'
_NON_DURATION_DAY=re.compile(
    r'(?:\b(?:yuan|rmb|cny|usd|eur|gbp|dollars?|meals?|times?|stops?|visits?|once|twice)'
    rf'|(?:[¥￥$€£]|\b(?:usd|cny|rmb|eur|gbp))\s*\d+(?:[.,]\d+)*){_PER_DAY}'
    r'|(?:元|块|顿|餐|次)\s*[/／]\s*[天日]'
    rf'|(?P<addition>\badd(?:ing)?\s+(?:[a-z-]+\s+){{0,3}}?{_EN_OUTING}{_EN_OUTING_LIST}'
    rf'|(?:添加|加入|加一|加个){_ZH_OUTING_LIST})'
    rf'|\b(?P<outing>(?:(?P<include>including|include)\s+)?{_EN_OUTING}){_EN_OUTING_LIST}'
    r'|其中(?:的)?\s*(?:一|1)天'
    r'|哪(?:一|1)?[天日]|\b(?:which|what)\s+day\b'
    rf'|(?:包含|包括|加上){_ZH_OUTING_LIST}'
    r'|(?P<zh_outing>(?<![十\d])(?:一|1)[天日]游)'
    r'|(?<![零一二两三四五六七八九十百千万\d])(?:一|1)[天日]\s*(?:吃|用餐|花|预算|[¥￥$])?\s*'
    r'[零一二两三四五六七八九十百千万\d.]{1,12}\s*(?:元|块|顿|餐|次)'
    r'|[零一二两三四五六七八九十百千万\d]\s*(?:元|块|顿|餐|次)\s*(?:一|1)天',re.I)
# Match day words in the original context so that a repeated "day" inside
# Sunday or the 天 in 天津 cannot rescue a rate. No surrounding verb is required.
_DAY_WORD=re.compile(
    r'\b(?:a|one|1|full|whole|single|all)[ -]+(?P<count>day)\b'
    r'|\b(?P<trip>day)(?=[ -]trip\b)|(?P<zh>(?<=[一1整全])[天日])',re.I)
_TRIP_NOUN=re.compile(r'\b(?:trip|itinerary|tour|visit|stay|vacation|journey)\b',re.I)
_CALENDAR_DAY=re.compile(
    r'(?:[明今昨后前每半]|星期|礼拜|周|第[一二两三四五六七八九十\d]+|月\d{1,2})[天日]'
    r'|有一天(?=想|要去)|\b(?:half a|first|last|next|each|every) day\b'
    r'|\ba day in (?:January|February|March|April|May|June|July|August|September|October|November|December)\b',re.I)


_TOTAL_CHANGE=re.compile(
    r'\b(?:make|change|switch)\s+(?:it|that|the (?:whole )?(?:trip|itinerary))(?:\s+to)?$'
    r'|(?:改成|改为|换成|改到|调整为)$',re.I)
_PART_OF_TRIP=re.compile(
    r'\b(?:part of|as one of|(?:during|within) (?:the|this|our|my) (?:trip|itinerary))\b'
    r'|其中|一部分|行程(?:中|里|内)|这趟(?:旅行|行程)中',re.I)
_OUTING_DESTINATION=re.compile(r'\s+(?:to|in)\s+([^,.;!?\n]+)',re.I)


def _attached_outing(text,match,city,prior,index):
    # Locate the main destination before the outing, across commas and party
    # details. "Help me with a day trip to Shanghai" has no preceding plan.
    if match['include']:return True
    before=text[:match.start()].rstrip()
    if match['addition']:
        return prior is not None or (city is not None and city['query'].casefold() in before.casefold())
    # A day excursion named inside an already bound trip does not set the
    # length of that trip. Use the original destination even if the model
    # substituted the excursion's destination on this turn.
    if prior is not None:
        if _PART_OF_TRIP.search(text):return True
        main_city=_normalize(prior['query'])
        if city is not None and city['source_index']==index:
            # A correction with a newly sourced destination still goes through
            # the existing city-change and date-boundary checks.
            change=before.removesuffix(city['query']).rstrip() if match['zh_outing'] else before
            if _TOTAL_CHANGE.search(change):main_city=_normalize(city['query'])
        # Compare the destination next to the outing. A departure city or
        # the mere presence of the old name elsewhere does not establish it.
        if match['zh_outing']:
            place=re.split(r'[，。！？,;；!?]',before)[-1].strip()
            if not place or _TOTAL_CHANGE.search(place):return False
            return not _normalize(place).removesuffix('市').endswith(main_city.removesuffix('市'))
        destination=_OUTING_DESTINATION.match(text,match.end('outing'))
        if destination:return not _normalize(destination[1]).startswith(main_city)
        if not before or _TOTAL_CHANGE.search(before):return False
        return not _normalize(before).endswith(main_city)
    if match['zh_outing']:return False
    sentence=re.split(r'[.!?。！？\n]',before)[-1].strip()
    linked=re.search(r'\b(?:with|and)$',sentence,re.I)
    lead=sentence[:linked.start()].rstrip(' ,;') if linked else sentence
    main=_TRIP_NOUN.search(lead)
    if linked and (PLAN_REQUEST.match(lead) or main and main.end()==len(lead)):return True
    if city is None:return False
    query=city['query'].casefold()
    if query not in before.casefold():return False
    if linked and (main or readonly_plan_requested(lead,city)):return True
    # An excursion to a different place can follow a separate sentence, or
    # have intervening modifiers. Do not infer a length from its destination.
    destination=_OUTING_DESTINATION.match(text,match.end('outing'))
    return bool(destination and not destination[1].casefold().startswith(query)
                and (_TRIP_NOUN.search(before) or PLAN_REQUEST.match(before)))


def _non_duration_quote(turns,ref,city,pending_city):
    # parse_flow rebinds restored facts. A new city proposal for the outing
    # cannot erase the earlier destination of a still-pending trip.
    index=ref['source_index']
    text,quote=turns[index].text,ref['quote']
    prior=next((c for c in (pending_city,city) if c is not None and c['source_index']<index),None)
    def mask(match):
        if match['outing'] or match['zh_outing'] or match['addition']:
            if not _attached_outing(text,match,city,prior,index):return match[0]
        return ' '*len(match[0])
    remaining=_NON_DURATION_DAY.sub(mask,text)
    if remaining==text:return False
    remaining=_CALENDAR_DAY.sub(lambda match:' '*len(match[0]),remaining)
    # A bare calendar noun (e.g. "best day" or "second day") cannot rescue
    # a unit. A short source may quote just the day word within a count.
    days=[day.start(day.lastgroup) for day in _DAY_WORD.finditer(remaining)]
    # A model can also cite only the ordinal or question, outside the masked
    # rate/outing span. That day still needs its own evidence of a length.
    affected=bool(re.search(r'\bday\b|[天日]',quote,re.I))
    for source in re.finditer(re.escape(quote),text):
        start,end=source.span()
        if remaining[start:end]!=quote:affected=True
        if any(start<=day<end for day in days):return False
    return affected


def intake_prompt(locale,turns,*,discussion_only=False,scene=None):
    dates=', '.join(turn.question_day.isoformat() for turn in turns)
    system=answer_prompt(locale)+' '+CURRENT_SYSTEM+' Original traveler messages have source indices 0 through '+str(len(turns)-1)+'. Stored memory data is not an indexed traveler message. A week without a stated day (such as 下周 or next week) is not an exact start date: keep start_date null with the original uncertainty, and plan by day numbers without asking again. Resolve stated weekdays against their original message day. Original local China days in that order: '+dates
    system+=('\nYear-first dates 26.12.01 and 26年12月1日 both mean 2026-12-01; YY denotes 20YY. '
             'Return every supplied day count with its own field_sources entry: for 三天, '
             'duration_days=3 and {field:"duration_days",source_index:<its original index>,quote:"三天"}. '
             'A known duration without that exact original source entry is invalid. '
             'One day often has no digit: when the length of the requested plan is a day, a full day, one day, 一天 or 一整天, '
             'return duration_days=1 and quote those exact words. Half a day, a date or weekday (a day in March, 哪一天), '
             'someday (有一天想去) and one day inside a longer trip (第一天) state no length. '
             'Quote the whole trip length only. Daily rates (500 yuan a day, 一天五百元), frequencies (two meals a day, '
             '一天两顿饭) and side trips (including a day trip to Suzhou, 其中一天去苏州) do not give that length. '
             'Every known observation needs its own original field_sources entry; unstated values stay missing. '
             'No fixed commitments means fixed_items:[]; luxury describes a preference, not a fixed booking.')
    if discussion_only:
        system+=(' This conversation is discussing a separate proposal after a conflict with the saved itinerary. '
                 'For discuss intent, answer the current discussion usefully, including requested refinements, rather than a saving acknowledgement. '
                 'Keep the saved itinerary and its bookings unchanged; never claim the separate proposal was saved. '
                 'If the traveler changes topic, answer that topic normally.')
    system+=(' A new complete/repeated request uses latest source_index='+str(len(turns)-1)+
             ' as planning_request_index; short parameter replies keep the earlier root. '
             'Fact quotes keep original indices. Refusal holds until a new explicit request; '
             'translation, quotation and consultation grant nothing.')
    system+='\n'+SOURCE_LANGUAGE
    return system if scene is None else system+'\n'+scene


class MaskedAnchor(Exception):
    """#2903 (CJ_LIO_MEMORY_MASK): the origin of a stopped Memory item is the planning context's publication barrier or
    date boundary, or itself holds publication. Leaving it out would lose that hold, keeping it would hand its text to
    a model, and no fence refuses it (it is not erased): this turn does not plan. `execute` returns None (the read-only
    answer, which masks it); the fallback tool path keeps no history. `reason` is 'held' or 'anchor' only."""
    def __init__(self,reason):
        super().__init__(reason)
        self.reason=reason


class NationalLioPlanning:
    def __init__(self,database,plan_and_save,*,calendar=None,message_context=None):
        self.database,self.plan_and_save=database,plan_and_save
        self.calendar=calendar
        self.message_context=message_context

    def scene_context(self,binding,now):
        return self.plan_and_save.scene_context(binding,now)

    def safety_originals(self,binding,text,question_day=None):
        # P0-4 (12-08 drill): the traveler's own recent originals in this conversation (at most MAX_TURNS), read the
        # same way as the answer context, for the safety lines' allergy check.
        today=question_day or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        # Read for code only (lio_safety.allergy_context), never a model: not noted (lio_context_given).
        from cj_message.lio_context_given import suspended
        with suspended(getattr(binding,'run_id',None)):
            texts,_,_=self.context(binding,PlanningTurn(text,today),answer_only=True)
        return tuple(texts[:-1])

    def context(self,binding,current,*,answer_only=False):
        if self.message_context is None:return self._read_context(binding,current,sourced=False,answer_only=answer_only)
        # Hold the current MESSAGE's genuine authority while reading its own
        # segment. This never acquires an old RUN/Memory holder or replays it.
        with self.message_context.hold_for_effect(binding)as holder:
            return self._read_context(binding,current,sourced=holder.reference.message_version=='MESSAGE-send.2',
                                      answer_only=answer_only)

    def _read_context(self,binding,current,*,sourced,answer_only=False):
        # Older MESSAGE paths retain their existing completed-only behavior.
        with self.database.connect(binding.scope) as db:
            rows=db.execute('SELECT m.message_id,m.sequence,m.raw_input,m.input_sha256,m.demo_question_day,r.status '
                'FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
                'WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s '
                'AND m.demo_dialogue_protocol=%s AND m.sequence<%s ORDER BY m.sequence DESC LIMIT %s',
                (binding.scope,binding.conversation_id,binding.generation,LIO_VERSION,binding.message_sequence,MAX_TURNS)).fetchall()
            pending=db.execute('SELECT m.message_id,e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) '
                + ('JOIN cj_run_record r USING(scope,run_id) 'if sourced else '')+
                "WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s AND m.sequence<%s "
                + ("AND r.status='completed' "if sourced else '')+
                "AND e.kind='effect_committed' AND e.value LIKE %s ORDER BY m.sequence DESC,e.sequence DESC LIMIT 1",
                (binding.scope,binding.conversation_id,binding.generation,binding.message_sequence,CONTEXT+'%')).fetchone()
            continuous=[]
            for row in rows:
                if row[-1]!='completed':break
                continuous.append(row)
            previous=(None if pending is None else json.loads(pending[1].removeprefix(CONTEXT)))
            if previous is not None and previous.get('status')in AUTHORITY_BARRIERS and previous.get('authority_barrier_message_id')is None:
                previous=dict(previous,authority_barrier_message_id=pending[0])
            if previous is not None and previous.get('city',{}).get('status')=='resolved'and previous.get('resolved_city_source_message_id')is None:
                previous=dict(previous,resolved_city_source_message_id=pending[0])
            if pending is not None and pending[0]not in {row[0]for row in continuous}:
                if sourced:
                    # A failed answer is not a human revocation. Keep known
                    # denials across it, but no cached facts or planning grant.
                    previous=dict(authority='none',status='consult',facts={},
                        **{key:previous[key]for key in ('authority_barrier_message_id',
                            'date_boundary_message_id','resolved_city_source_message_id',
                            'nonplanning_message_ids')if key in previous})
                else:previous=None
            if sourced:
                from cj_run.core import TERMINAL
                continuous=[]
                for row in rows:
                    if row[-1]not in TERMINAL:break
                    # An undated failed original is only safe as plain
                    # conversation text. It cannot enter date or draft evidence.
                    if (row[4]is None and row[-1]!='completed'
                            and not (answer_only and row[-1]in ('failed','unknown'))):
                        break
                    continuous.append(row)
            window={row[0]for row in continuous}
            anchors=set()if previous is None else {ref['message_id']for fact in previous.get('facts',{}).values()for ref in fact['sources']}
            for key in ('date_boundary_message_id','resolved_city_source_message_id','authority_barrier_message_id'):
                if previous is not None and previous.get(key)is not None:anchors.add(previous[key])
            older=anchors-{row[0]for row in continuous}
            if older:
                # Keep the originals backing already answered facts even after
                # they leave the recent window. Scope/generation/erasure and
                # the original completed-only path remain unchanged; M2 reads below
                # additionally require the genuine current source holder.
                saved=db.execute('SELECT m.message_id,m.sequence,m.raw_input,m.input_sha256,m.demo_question_day,r.status '
                    'FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
                    'WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s '
                    'AND m.demo_dialogue_protocol=%s AND m.sequence<%s AND m.message_id=ANY(%s)',
                    (binding.scope,binding.conversation_id,binding.generation,LIO_VERSION,binding.message_sequence,list(older))).fetchall()
                if {row[0]for row in saved}!=older or not sourced and any(row[-1]!='completed'for row in saved):
                    raise Unavailable('original nationwide fact source unavailable')
                continuous=sorted([*continuous,*saved],key=lambda row:row[1],reverse=True)
        if not answer_only and continuous:
            continuous,previous=self._without_erased(binding,continuous,previous,window=window)
        originals=[];refs=[]
        for mid,sequence,raw,digest,day,status in continuous:
            if sourced:
                original=self.message_context.active_source_original(binding,mid)
                raw=original.stored.raw
                digest=original.reference.input_sha256
                # Newly admitted failed/unknown originals need their own day.
                # Completed history keeps the accepted completed-only fallback.
                if (day is None and status!='completed'
                        and not (answer_only and status in ('failed','unknown'))):
                    raise Unavailable('original nationwide source day unavailable')
            if raw is None:raise Unavailable('original nationwide context was erased')
            command=Command.parse_original(bytes(raw))
            if command.conversation_id!=binding.conversation_id or command.message_id!=mid or sha256(command.raw).hexdigest()!=digest:
                raise Unavailable('original nationwide context differs')
            originals.append((json.loads(command.raw)['text'],day))
            refs.append(dict(conversation_id=binding.conversation_id,generation=binding.generation,message_id=mid,sequence=sequence,input_sha256=digest))
        refs=tuple(reversed(refs))
        if previous is not None and previous.get('facts'):
            # P-3 follow-up (#2643): a stored planning context's fact values are derived data (reminders 618): a reply
            # that saw them keeps the old rule.
            from cj_message.lio_context_given import note_derived
            note_derived(getattr(binding,'run_id',None))
        # P-3 follow-up (#2643): every earlier original this read hands on counts as given as text to this RUN's models,
        # unless the answer context reads it under `suspended` and notes only what it shows (lio_context_given).
        from cj_message.lio_context_given import note
        note(getattr(binding,'run_id',None),originals=[ref['message_id']for ref in refs])
        if answer_only:
            return (*[text for text,_ in reversed(originals)],current.text),refs,None
        turns=tuple(PlanningTurn(text,day or current.question_day) for text,day in reversed(originals))
        if sourced:
            uncompleted=[mid for mid,_,_,_,_,status in continuous if status!='completed']
            if uncompleted:
                previous=(dict(authority='none',status='consult',facts={})if previous is None else dict(previous))
                previous['uncompleted_request_message_ids']=uncompleted
            holds=[ref['message_id']for turn,ref in zip(turns,refs)if publication_held(turn.text)]
            if holds:
                previous={}if previous is None else previous
                existing=previous.get('authority_barrier_message_id')
                ids=[ref['message_id']for ref in refs]
                barrier=max([*holds,*([existing]if existing is not None else [])],key=ids.index)
                previous=dict(previous,authority='none',status='discussion',authority_barrier_message_id=barrier)
        return (*turns,current),refs,previous

    def _without_erased(self,binding,rows,previous,*,window=None):
        """#2717 (with P-3's switch CJ_LIO_MEMORY_MASK, off by default): the planning context leaves out an earlier
        original under the erasure fence, as P-3 does for the answer context (the same `lio_memory_mask.read_mask`, so
        every path leaves out the same messages). Kept, the publication fence refuses the whole turn (context_invalid)
        for as long as the original stays in the window. This only puts less in the context; it relaxes no fence.

        A planning context that leaned on a left-out message falls back to the conservative one a failed answer gets
        (no facts, no planning grant, the known date boundary and publication barrier kept). When the left-out message
        is that barrier or date boundary, or itself holds publication, nothing is left out: the turn ends as before
        rather than lose a hold. Unreadable: unchanged.

        #2951: a planning grant (authority other than 'none') leans on the request messages recorded with it
        (`authority_source_message_ids`); one of them left out falls back too. A grant recorded before the field existed
        (its root unknown) is weighed as before. The fallback keeps the read-only data restriction (less of
        the read-only originals, never fewer restrictions) and drops the originals that only the old context's anchors
        had pulled in from outside the recent `window`.

        #2903: the origin of a stopped (paused or withdrawn) item (`Mask.masked`) is left out the same way, with the same
        fallback. No fence refuses it, so when it is the barrier or date boundary, or itself holds publication, the turn
        does not plan at all (`MaskedAnchor`). An erased barrier kept as above still has the stopped origins left out."""
        from cj_memory.given import mask_enabled
        if not mask_enabled():return rows,previous
        from .lio_memory_mask import read_mask
        refs=[dict(conversation_id=binding.conversation_id,generation=binding.generation,message_id=mid,sequence=sequence,
                   input_sha256=digest)for mid,sequence,_,digest,_,_ in rows]
        mask=read_mask(self.database,binding,refs)
        if mask is None or not (mask.dropped or mask.masked):return rows,previous
        audit=logging.getLogger('cj_usage.audit')
        dropped=mask.dropped
        masked=mask.masked-dropped
        held=held_masked=False
        for mid,_,raw,_,_,_ in rows:
            if mid in dropped or mid in masked:
                try:holds=publication_held(json.loads(Command.parse_original(bytes(raw)).raw)['text'])
                except Exception:holds=True
                if mid in dropped:held=held or holds
                else:held_masked=held_masked or holds
        anchors={previous.get(key)for key in ('authority_barrier_message_id','date_boundary_message_id')}if previous else set()
        if held_masked or anchors&masked:
            reason='held'if held_masked else'anchor'
            audit.info('LIO_PLANNING_MASKED_DECLINED run_id=%s reason=%s',binding.run_id,reason)
            raise MaskedAnchor(reason)
        left,pinned=dropped|masked,frozenset()
        if held or anchors&dropped:
            audit.info('LIO_PLANNING_ERASED_KEPT run_id=%s dropped=%d reason=%s',binding.run_id,len(dropped),
                       'held'if held else'anchor')
            if not masked:return rows,previous
            # The erased originals stay where they are (the fence still refuses the turn); only stopped origins go.
            left,pinned=masked,dropped
        kept=[row for row in rows if row[0]not in left]
        if previous is not None:
            used={ref.get('message_id')for fact in previous.get('facts',{}).values()for ref in fact.get('sources',())}
            used.add(previous.get('resolved_city_source_message_id'))
            for key in ('nonplanning_message_ids','read_only_data_message_ids','uncompleted_request_message_ids'):
                used.update(previous.get(key,()))
            granted=previous.get('authority','none')!='none'
            roots=previous.get('authority_source_message_ids')
            reset=bool(used&left)or granted and roots is not None and bool(set(roots)&left)
            if reset:
                readonly=[mid for mid in previous.get('read_only_data_message_ids',())if mid not in left]
                previous=dict(authority='none',status='consult',facts={},
                    **{key:previous[key]for key in ('authority_barrier_message_id','date_boundary_message_id')
                       if previous.get(key)is not None},
                    nonplanning_message_ids=[mid for mid in previous.get('nonplanning_message_ids',())if mid not in left],
                    **({'read_only_data_message_ids':readonly}if readonly else {}))
                if window is not None:
                    keep=window|pinned|{previous.get(key)for key in ('authority_barrier_message_id','date_boundary_message_id')}
                    kept=[row for row in kept if row[0]in keep]
        else:reset=False
        if masked:
            # Counts only: how many originals were left out of those read, and of them how many stopped origins.
            audit.info('LIO_PLANNING_MASKED_DROPPED run_id=%s dropped=%d masked=%d context_reset=%s',binding.run_id,
                       len(rows)-len(kept),len(masked),reset)
        else:
            audit.info('LIO_PLANNING_ERASED_DROPPED run_id=%s dropped=%d context_reset=%s',binding.run_id,len(rows)-len(kept),reset)
        return kept,previous

    def answer_context(self,binding,messages):
        # This profile already classifies complete original user context. The
        # fallback tool path receives that same context and its source refs.
        current=PlanningTurn(messages[-1]['content'],datetime.now(ZoneInfo('Asia/Shanghai')).date())
        if standalone_question(current.text):return messages,()
        try:turns,refs,_=self.context(binding,current)
        except MaskedAnchor:return messages,()   # #2903: a stopped origin held the context; no history (counts logged)
        return [*messages[:-1],*(traveler_message(t.text) for t in turns)],refs

    def readonly_answer_context(self,binding,messages):
        current=PlanningTurn(messages[-1]['content'],datetime.now(ZoneInfo('Asia/Shanghai')).date())
        if standalone_question(current.text):return messages,()
        # F1 (#2374): a stand-alone travel or payment question keeps none of the earlier plan's words when
        # CJ_LIO_PRACTICAL_STANDALONE=on; off, the context below is unchanged.
        from .lio_practical_question import practical_standalone
        if practical_standalone(current.text):return messages,()
        from cj_message.lio_context_given import note,suspended
        with suspended(getattr(binding,'run_id',None)):
            texts,refs,_=self.context(binding,current,answer_only=True)
        mask=None
        from .lio_memory_mask import mask_enabled
        if mask_enabled():
            # P-3 (#2643, CJ_LIO_MEMORY_MASK): an erased original is left out with its reference, the origin of a stopped
            # item becomes a placeholder, and only replies that may carry a stopped item are withheld. Unreadable: the
            # context below is unchanged (and its replies keep the all-or-nothing rule).
            from .lio_memory_mask import apply_to_originals,read_mask
            mask=read_mask(self.database,binding,refs)
            if mask is not None:
                from cj_message.lio_context import answer_locale,selected_lio_original_for
                try:
                    original=selected_lio_original_for(self.database,binding)
                    locale=answer_locale(current.text,None if original is None else original.locale)
                except Exception:
                    locale=answer_locale(current.text,None)
                texts,refs=apply_to_originals(mask,texts,refs,locale)
        # What follows hands these originals to the model: as text unless the mask made them the placeholder.
        note(getattr(binding,'run_id',None),originals=[ref['message_id']for ref in refs
                                       if mask is None or ref['message_id']not in mask.masked])
        if dialogue_history_enabled(binding):
            # P0-A (five-traveler drill 12-08): every earlier original is followed by its reply or a fixed placeholder; the
            # originals and refs are those of the switch-off context. A read failure keeps the switch-off context below.
            from .lio_dialogue_history import answer_context
            alternating=answer_context(self.database,binding,messages[:-1],texts,refs,current.text,mask=mask)
            if alternating is not None:return alternating,refs
        return [*messages[:-1],*(traveler_message(text) for text in texts)],refs

    def _intake_output(self,worker,binding,messages,system,source_index,refs):
        """The intake model's whole output, or None when it ran out of its token cap (#3317). A cut-off intake is
        unusable like a rejected one, so the RUN goes on as after a rejection (no write; the answer model replies). Its
        attempt stays unknown in the journal and is not retried. Every other failure is raised as before."""
        from cj_agent.provider import ProviderUnknown,output_truncated
        try:
            return ''.join(worker._registered_stream(binding,'model.lio_intake.0','model.lio_intake.9',
                (messages,system,worker.provider,source_index),message_refs=refs))
        except ProviderUnknown as error:
            if not output_truncated(error):raise
            logging.getLogger('cj_usage.audit').warning('LIO_INTAKE_TRUNCATED run_id=%s',binding.run_id)
            return None

    def execute(self,worker,binding,state,text,original):
        fixed=self_description(text,original.locale) or greeting_reply(text,original.locale)
        if fixed is not None:return self._reply(worker,binding,state,fixed)
        if META_QUESTION.fullmatch(text) or DIRECT_ANSWER.fullmatch(text):return None
        capital=ENGLISH_CAPITAL_QUESTION.fullmatch(text)
        if capital is not None and not CAPITAL_PLANNING_TAIL.search(capital['country']):return None
        today=original.question_day or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        try:turns,refs,previous=self.context(binding,PlanningTurn(text,today))
        except MaskedAnchor:
            # #2903: a stopped origin held the planning context; the read-only answer masks it (LIO_PLANNING_MASKED_DECLINED).
            return None
        worker.lio_context_city=context_city(previous)
        if not refs and previous is None and _READONLY_DETAILS.fullmatch(text):
            # Planning has no eligible history here. The ordinary model can
            # still read the traveler's words from the failed turn.
            return None
        dated_city=_DATED_CITY_QUESTION.fullmatch(text)
        if (dated_city is not None and previous is None and binding.message_sequence==1
                and not self.plan_and_save.has_saved_itinerary(binding)):
            city=dated_city['zh_city'] or dated_city['en_city']
            if known_city_term(city):
                mid=binding.message_id
                quote=dated_city['zh_date'] or dated_city['en_date']
                facts={'city':dict(value=dict(query=city,normalized_name=None,province=None,source_index=0,quote=city),
                                  sources=[dict(message_id=mid,quote=city)]),
                       'start_date':dict(value=(turns[-1].question_day+timedelta(days=1)).isoformat(),
                                         sources=[dict(message_id=mid,quote=quote)])}
                state=self._context(worker,binding,state,dict(authority='none',status='needs_details',
                                                              facts=facts,nonplanning_message_ids=[],**_days_asked(binding)))
                return self._clarify(worker,binding,state,original.locale,'',[],['duration_days'])
        literal=literal_duration_question(text)
        if (literal is not None and previous is None and binding.message_sequence==len(turns)
                and all(self_description(turn.text,original.locale)is not None for turn in turns[:-1])
                and not self.plan_and_save.has_saved_itinerary(binding)):
            days,quote=literal
            # This is sourced code-owned state, not a fabricated model result
            # or publication grant. The ordinary compiler rechecks these exact
            # originals if a later sourced follow-up supplies a destination.
            state=self._context(worker,binding,state,dict(authority='none',status='needs_details',
                facts={'duration_days':dict(value=days,sources=[dict(message_id=binding.message_id,quote=quote)])},
                nonplanning_message_ids=[]))
            reply=('你想去哪个城市玩'+str(days)+'天？'if original.locale=='zh'else
                   'Which city would you like to visit for '+str(days)+(' day?'if days==1 else' days?'))
            return self._reply(worker,binding,state,reply)
        # Label originals independently of unindexed Memory packets. The
        # accepted main parser and its Memory-offset rules remain unchanged.
        messages=[dict(role='user',content='Original traveler source_index='+str(index)+
            ' (quote only the following original text):\n'+turn.text)for index,turn in enumerate(turns)]
        # #2654 (CJ_LIO_INTAKE_TURNS, off by default): which earlier originals were already answered, never the answers.
        if intake_turns_enabled():messages=intake_turns(self.database,binding,messages,refs,original.locale)
        memory_offset=0
        if worker.memory_run is not None:
            # #2084: through the consent and health/religion guard when CJ_LIO_MEMORY_GUARD=on; off, unchanged.
            from cj_message.lio_plan_memory import guarded
            memory_messages=guarded(worker,binding,worker.memory_run.messages(text))[0]
            messages=[*memory_messages[:-1],*messages]
            # Code-owned Memory user slots precede the indexed originals; the
            # model may count them, so source locators are corrected by quote.
            memory_offset=len(memory_messages)-1
        unreferenced=len(messages)
        if worker.message_context is not None:messages=worker.message_context.answer_messages(binding,messages)
        referenced=len(messages)!=unreferenced   # an edit or trip reference added quoted context for the intake
        system=intake_prompt(original.locale,turns,discussion_only=previous is not None and previous.get('status')=='different_trip',
                             scene=self.scene_context(binding,datetime.now(timezone.utc)))
        booking_unclear=False;question_fields=[];facts={};rejected=False
        partial=partial_save_enabled(getattr(binding,'scope',None))
        from .lio_clarification_link import enabled as clarification_link_enabled,linked_days
        clarified=(linked_days(previous,text,refs[-1]['message_id']if refs else None)
                   if previous is not None and clarification_link_enabled()else None)
        intake_aside=[];unnamed_aside=False   # CJ_LIO_FIXED_PARTIAL_SAVE: fixed items taken out of a refused intake
        read_only=ReadOnlyPlanningData()
        from .lio_intake_skip import consult_flow,generic_first_question,generic_later_question,skip_intake_enabled,skip_later_enabled
        skipped=(skip_intake_enabled(getattr(binding,'scope',None)) and (
                 (getattr(binding,'message_sequence',None)==1 and generic_first_question(text,turns=turns,refs=refs,previous=previous))
                 # #1729 part 2 / #2316 c-1 (CJ_LIO_SKIP_INTAKE_LATER, off by default): a later generic question in a
                 # conversation that so far held only such questions and left only the empty consultation.
                 or (skip_later_enabled() and generic_later_question(text,turns=turns,previous=previous,referenced=referenced))))
        if skipped:
            # A generic question with no place, date or plan word (and, later, no planning history): the intake can only
            # answer "consult". Latency switch.
            logging.getLogger('cj_usage.audit').info('LIO_INTAKE_SKIPPED run_id=%s',binding.run_id)
        with capture_rejected_intake(binding,check_running=lambda:worker._running(binding))as capture:
            raw=(json.dumps(consult_flow(len(turns)-1)) if skipped else
                 self._intake_output(worker,binding,messages,system,len(turns)-1,refs))
            def parse(output):
                return parse_flow(output,turns,refs,binding.message_id,previous,schema=OptionalIntake,clarified_days=clarified,
                                  memory_offset=memory_offset,read_only=read_only,lenient_fixed=partial)

            def without_fixed(error):
                # CJ_LIO_FIXED_PARTIAL_SAVE, last resort at the intake: the same output without any fixed item. Their
                # words (when they are the traveler's) are named in the follow-up; a refusal without them is a refusal.
                nonlocal intake_aside,unnamed_aside
                bare=strip_fixed_output(raw) if partial else None
                if bare is None:return None
                output,items=bare
                try:parsed=parse(output)
                except (DateSourceUnclear,BookingSourceUnclear,InvalidInput,ValueError,UnicodeError):return None
                # An entry's words: its quote, or the entry itself when the model wrote a bare string (Opus review of #2234).
                quotes=[item.get('quote') if type(item) is dict else item for item in items]
                named=[q for q in dict.fromkeys(q for q in quotes if type(q) is str)
                       if q.strip() and any(q in turn.text for turn in turns)]
                intake_aside=[dict(description=q) for q in named]
                unnamed_aside=any(type(q) is not str or q not in named for q in quotes)
                logging.getLogger('cj_usage.audit').info('LIO_FIXED_INTAKE_SET_ASIDE run_id=%s code=%s count=%s named=%s',
                    binding.run_id,diagnostic_code(error),len(items),len(intake_aside))
                return parsed
            try:
                if raw is None:raise _IntakeCutOff
                intake,question_fields,facts=parse(raw)
            except _IntakeCutOff:rejected=True
            except DateSourceUnclear:
                return self._answer(worker,binding,state,original.locale,
                    '这个日期表达我还拿不准，可以给出具体的年月日吗？',
                    'I am not sure which date that expression means. Could you give the year, month and day?')
            except BookingSourceUnclear as error:
                retried=without_fixed(error)
                if retried is None:intake=error.control;booking_unclear=True
                else:intake,question_fields,facts=retried
            except (InvalidInput,ValueError,UnicodeError) as error:
                retried=without_fixed(error)
                if retried is not None:
                    intake,question_fields,facts=retried
                else:
                    logging.getLogger('cj_usage.audit').warning('LIO_INTAKE_REJECTED run_id=%s code=%s detail=%s output_sha256=%s output_bytes=%s',
                        binding.run_id,diagnostic_code(error),getattr(error,'detail','')or'-',sha256(raw.encode('utf-8','surrogatepass')).hexdigest(),len(raw.encode('utf-8','surrogatepass')))
                    capture.reject(diagnostic_code(error),raw.encode('utf-8'))
                    rejected=True
        if rejected:
            clarification=self._clarify_bare_destination(worker,binding,state,original.locale,text,previous)
            if clarification is not None:return clarification
            state=self._hold_rejected_context(worker,binding,state)
            outline=(literal_itinerary(text)if binding.message_sequence==1 else
                     _duration_followup_outline(turns,refs,previous,binding.message_sequence))
            if outline is not None and (binding.message_sequence==1 or
                    not self.plan_and_save.has_saved_itinerary(binding)):
                city,days=outline
                return self._discuss(worker,binding,state,original.locale,turns,refs,
                    day_count=days,destination=city,context_rejected=True)
            return None
        if isinstance(intake,ReadOnlyPlanningQuestion):
            held=publication_held(text)
            # A control-only question grants no publication authority. A later
            # full intake must ground any grant in the original traveler text.
            state=self._context(worker,binding,state,dict(authority='none',
                status='discussion'if held else'needs_details',facts=facts,nonplanning_message_ids=[],**_days_asked(binding),
                **({'authority_barrier_message_id':binding.message_id}if held else {})))
            return self._clarify(worker,binding,state,original.locale,intake.reply,question_fields,['duration_days'])
        # Withhold only after parse_flow validated and rebound the original sources.
        # Neither the execution nor the read-only projection may use a daily unit.
        pending_city=None
        if read_only.duration_days==1 and previous is not None and previous.get('status')=='needs_details':
            # Look up the actual retained message, not its old numerical index.
            old=previous.get('facts',{}).get('city')
            if old and old['sources']:
                pending_city=next((dict(old['value'],source_index=i) for i,row in enumerate(refs)
                                   if row['message_id']==old['sources'][0]['message_id']),None)
        non_duration=read_only.duration_days==1 and all(
            _non_duration_quote(turns,ref,read_only.city,pending_city)
            for ref in read_only.sources['duration_days'])
        if non_duration:
            read_only.duration_days=None
            read_only.sources.pop('duration_days')
            read_only.facts.pop('duration_days',None)
            if intake.duration_days is not None:
                intake=replace(intake,duration_days=None,sources={k:v for k,v in intake.sources.items()if k!='duration_days'})
                facts.pop('duration_days',None)
            question_fields=[]  # let _clarify ask for the missing length in the request language
        if isinstance(intake,Intake) and intake.city is not None:
            # A locator for the whole short request 「去成都」 names only its
            # literal place; the request verb is not part of the lookup name.
            literal=destination_query(turns[intake.city['source_index']].text,intake.city['query'])
            if literal is not None and literal!=intake.city['query']:
                intake=replace(intake,city=dict(intake.city,query=literal))
        calendar=self.calendar if self.calendar is not None and original.protocol==LIO_VERSION_V3 else None
        if calendar is not None:
            converted=calendar.convert(worker,binding,state,intake,original,turns,refs)
            if converted is not None:return converted
        source_ids=[ref['message_id']for ref in refs]+[binding.message_id]
        boundary_mid=None if previous is None else previous.get('date_boundary_message_id')
        barrier_mid=None if previous is None else previous.get('authority_barrier_message_id')
        excluded=[]if previous is None else [mid for mid in previous.get('nonplanning_message_ids',[])if mid in source_ids]
        readonly_data=[]if previous is None else [mid for mid in previous.get('read_only_data_message_ids',[])if mid in source_ids]
        if intake.planning_request_index is None:excluded.append(binding.message_id)
        resolved_mid=None if previous is None else previous.get('resolved_city_source_message_id')
        if resolved_mid is None and previous is not None and previous.get('city',{}).get('status')=='resolved':
            sources=previous.get('facts',{}).get('city',{}).get('sources',[])
            if sources:resolved_mid=sources[0]['message_id']
        grant_roots=self._grant_roots(previous,None if intake.planning_request_index is None
                                      else source_ids[intake.planning_request_index])
        def context(worker,binding,state,value):
            nonlocal barrier_mid
            if 'city'not in value and previous is not None and previous.get('city')is not None:
                value=dict(value,city=previous['city'])
            value=self._with_grant(value,grant_roots)
            if value['status']in AUTHORITY_BARRIERS:
                barrier_mid=binding.message_id
            return self._context(worker,binding,state,dict(value,facts=facts,nonplanning_message_ids=list(dict.fromkeys(excluded)),
                **({'read_only_data_message_ids':list(dict.fromkeys(readonly_data))}if readonly_data else {}),
                **({'date_boundary_message_id':boundary_mid}if boundary_mid is not None else {}),
                **({'resolved_city_source_message_id':resolved_mid}if resolved_mid is not None else {}),
                **({'authority_barrier_message_id':barrier_mid}if barrier_mid is not None else {})))
        authority=self._authority(intake,previous,current_index=len(turns)-1,turns=turns,source_ids=source_ids)
        logging.getLogger('cj_usage.audit').info(
            'LIO_PLANNING_DISPOSITION run_id=%s current_index=%s request_index=%s intent=%s '
            'publication_hold=%s barrier_index=%s authority=%s',
            binding.run_id,len(turns)-1,intake.planning_request_index,intake.intent,
            intake.publication_hold,source_ids.index(barrier_mid)if barrier_mid is not None else None,authority)
        if intake.intent=='cancel':
            clarification=self._clarify_bare_destination(worker,binding,state,original.locale,text,previous)
            if clarification is not None:return clarification
            state=context(worker,binding,state,dict(authority='none',status='cancelled'))
            return self._answer(worker,binding,state,original.locale,'好，先不保存或修改行程。',"Okay, I won't save or change an itinerary.")
        # Facts choose the planning flow; advisory intent/needs_tools cannot
        # discard a clarification and send an incomplete plan to native tools.
        planning=authority!='none'and intake.planning_request_index is not None
        from .lio_planning_consult import consult_in_planning
        # #2807 L2 (reminders 568): the intake may drop the planning request index on a later question while the
        # conversation still holds a plan with authority ("Is the metro safe at night?"). For this answer decision
        # only, the held plan counts as planning; every other branch keeps `planning` as it was.
        held=publication_held(text)
        if consult_in_planning(intake,text,current=len(turns)-1,
                               planning=planning or authority!='none' and previous is not None,booking_unclear=booking_unclear,
                               held=held):
            # #2633 (CJ_LIO_PLANNING_CONSULT_ANSWER=1): a question inside an ongoing plan is answered by the answer path;
            # the plan context stays exactly as it was, and this message is never a later planning source.
            logging.getLogger('cj_usage.audit').info('LIO_PLANNING_CONSULT_ANSWERED run_id=%s status=%s',
                binding.run_id,previous.get('status')if previous is not None else'-')
            if previous is not None:
                self._context(worker,binding,state,dict(previous,nonplanning_message_ids=list(dict.fromkeys(
                    [*previous.get('nonplanning_message_ids',[]),binding.message_id]))))
                prior=previous.get('city')
                if prior is not None and prior.get('status')=='resolved'and len(prior.get('candidates',[]))==1:
                    worker.lio_city_context=CityReference(**prior['candidates'][0])
            return None
        readonly_request=read_only.city is not None and readonly_plan_requested(text,read_only.city)
        if (not readonly_request and read_only.city is not None and previous is not None
                and previous.get('status')not in AUTHORITY_BARRIERS
                and previous.get('authority_barrier_message_id')is None
                and (discussion_reply(text)or _READONLY_DETAILS.fullmatch(text)
                     or previous.get('status')=='needs_details'and any(
                         ref['source_index']==len(turns)-1 for ref in read_only.sources.get('duration_days',[])))):
            readonly_request=readonly_plan_requested(turns[read_only.city['source_index']].text,read_only.city)
        if (not planning and previous is None and not booking_unclear
                and not intake.publication_hold and not held
                and read_only.city is not None and readonly_plan_requested(text,read_only.city)
                and read_only.duration_days is None and (non_duration or question_fields==['duration_days'])):
            city=read_only.city
            literal=destination_query(turns[city['source_index']].text,city['query'])
            city_mid=source_ids[city['source_index']]
            question_facts=dict(read_only.facts,city=dict(value=dict(city,query=literal if literal is not None else city['query'],normalized_name=None,province=None),
                sources=[dict(message_id=city_mid,quote=city['quote'])]))
            state=self._context(worker,binding,state,dict(authority='none',status='needs_details',
                facts=question_facts,nonplanning_message_ids=list(dict.fromkeys([city_mid,binding.message_id])),
                read_only_data_message_ids=[binding.message_id],**_days_asked(binding)))
            return self._clarify(worker,binding,state,original.locale,intake.reply,question_fields,['duration_days'])
        if (not planning and not booking_unclear
                and not intake.publication_hold and read_only.city is not None
                and read_only.duration_days is not None and readonly_request
                and (not held or not publication_held(text,preview=True))):
            if held:barrier_mid=binding.message_id  # preview never releases a write restriction
            window=None
            start=read_only.start_date
            arrival=read_only.arrival_date
            departure=read_only.departure_date
            if start is not None and start['state']=='known'and arrival is not None and arrival['state']=='known'and start['value']!=arrival['value']:
                state=context(worker,binding,state,dict(authority='none',status='needs_details'))
                return self._answer(worker,binding,state,original.locale,
                    '行程开始日与已给的到达日不同，行程范围应从哪一天算起？',
                    'The trip start and arrival dates differ. Which date should define the itinerary range?')
            if start is None or start['state']!='known':start=arrival
            if start is not None and start['state']=='known':
                first=start['value']
                last=(datetime.fromisoformat(first)+timedelta(days=read_only.duration_days-1)).date().isoformat()
                if departure is not None and departure['state']=='known'and departure['value']!=last:
                    state=context(worker,binding,state,dict(authority='none',status='needs_details'))
                    return self._answer(worker,binding,state,original.locale,
                        '起止日期和天数对不上，你想按这个日期范围，还是按说的天数来安排？',
                        'The date range and day count do not match. Should I use the date range or the number of days you gave?')
                window=(first,last)
            city=read_only.city
            city_source=dict(source_index=city['source_index'],quote=city['quote'])
            facts.update(read_only.facts)
            data_sources={'city':[city_source],**read_only.sources}
            values={'city':dict(city,normalized_name=None,province=None),'duration_days':read_only.duration_days}
            for field,sources in data_sources.items():
                if field in values:facts[field]=dict(value=values[field],sources=[dict(message_id=source_ids[ref['source_index']],quote=ref['quote'])for ref in sources])
            readonly_data.append(binding.message_id)
            state=context(worker,binding,state,dict(authority='none',status='plan_preview'))
            return self._discuss(worker,binding,state,original.locale,turns,refs,
                day_count=read_only.duration_days,planning_window=window,destination=city['query'])
        if intake.publication_hold or held or not planning and intake.intent=='discuss':
            state=context(worker,binding,state,dict(authority='none',status='discussion'))
            # P0-A: with CJ_LIO_DIALOGUE_HISTORY the answer model writes the reply, never the intake model. Memory is
            # not extracted from this turn, exactly as the side reply below never did.
            if dialogue_history_enabled(binding):
                worker.lio_no_memory_extract=binding.run_id
                return None
            return self._reply(worker,binding,state,intake.reply)
        # The read-only continuation previously produced a preview with no
        # grant. A withheld length must not revive the earlier planning grant.
        if non_duration and pending_city is not None and not booking_unclear:
            # An added excursion can also be mislabelled as a new destination.
            # Never bind the old arrival or grant to that proposed city.
            side_city=(read_only.city is not None and read_only.city['source_index']==len(turns)-1
                       and not self._same_prior_city(read_only,previous)
                       and any(m['addition'] or m['outing'] or m['zh_outing'] for m in _NON_DURATION_DAY.finditer(text)))
            if side_city:
                facts=dict(previous['facts'])
            if side_city or intake.planning_request_index is None:
                state=context(worker,binding,state,dict(authority='none',status='needs_details'))
                return self._clarify(worker,binding,state,original.locale,'',[],['duration_days'])
        if planning and not booking_unclear:
            missing=[]
            if intake.city is None:missing.append('city')
            if intake.duration_days is None:
                fields={}if intake.extraction is None else intake.extraction['fields']
                complete_range=(intake.start_date is not None and intake.start_date['state']=='known'
                    and fields.get('departure',{}).get('date',{}).get('state')=='known')
                if not complete_range:missing.append('duration_days')
            if missing:
                state=context(worker,binding,state,dict(authority=authority,status='needs_details',
                    **({'city':previous['city']}if previous is not None and previous.get('city')is not None else {})))
                return self._clarify(worker,binding,state,original.locale,intake.reply,question_fields,missing[:1],
                    arrival=intake.extraction['fields'].get('arrival',{}).get('date'))
        if not planning and intake.intent=='consult' and intake.needs_tools and intake.city is None:
            from .real_services import _lio_transit_request
            if _lio_transit_request(messages):
                context(worker,binding,state,dict(authority='none',status='consult'))
                return None
        # #2437 (CJ_LIO_CONSULT_CITY): a consult that names a city has it resolved first, also when the intake needs no
        # tools, so the answer gets that city's visitor entries (八达岭护照). Unresolved or ambiguous: answered as before.
        from .lio_consult_city import consult_city_enabled
        consult_city=(not planning and intake.intent=='consult' and not intake.needs_tools and intake.city is not None
                      and consult_city_enabled())
        if not planning and intake.intent=='consult' and not (intake.needs_tools and intake.city is not None) and not consult_city:
            # JT 2026-11-25 B/D: consult questions use the detailed answer path,
            # never the intake side reply or a city question (answer first, then ask).
            context(worker,binding,state,previous if authority!='none'else dict(authority='none',status='consult'))
            return None
        if not planning and not (intake.intent=='consult'and (intake.needs_tools or consult_city)):
            state=context(worker,binding,state,previous if authority!='none'else dict(authority='none',status='consult'))
            if dialogue_history_enabled(binding):
                # P0-A: Memory only where the side reply extracted it (consult), never more.
                if intake.intent!='consult':worker.lio_no_memory_extract=binding.run_id
                return None
            return self._reply(worker,binding,state,intake.reply,collect_memory=intake.intent=='consult')
        if intake.city is None:
            state=context(worker,binding,state,dict(authority=authority,status='needs_city'))
            return self._clarify(worker,binding,state,original.locale,intake.reply,question_fields,['city'])
        resolution=self._previous_city(intake,previous,text)
        if resolution is None and consult_city:
            # A refusal before any request (AMap guard) is a definite failure: answer without the city.
            # An unknown outcome (BudgetUnknown) stays as on every registered exit.
            from cj_agent.provider import ProviderFailed
            try:resolution=worker.tools.resolve_city(worker,binding,intake.city)
            except ProviderFailed:resolution=dict(status='failed')
        elif resolution is None:resolution=worker.tools.resolve_city(worker,binding,intake.city)
        if consult_city and resolution['status']!='resolved':
            logging.getLogger('cj_usage.audit').info('LIO_CONSULT_CITY_UNRESOLVED run_id=%s status=%s',binding.run_id,resolution['status'])
            context(worker,binding,state,previous if authority!='none'else dict(authority='none',status='consult'))
            return None
        state=worker._event(binding,state,'effect_committed',CITY+json.dumps(resolution,ensure_ascii=False,separators=(',',':')))
        from cj_message.lio_context import LioCitation
        state=worker._event(binding,state,'effect_committed',LioCitation('city-resolution',
            '高德行政区划' if original.locale=='zh' else 'Amap Administrative Districts',None,
            resolution['source'].get('observed_at')).effect())
        prior_resolution=None if previous is None else previous.get('city')
        if planning and prior_resolution is not None and prior_resolution['status']=='resolved':
            same_resolved=(resolution['status']=='resolved'and
                {candidate['adcode']for candidate in resolution['candidates']}==
                {candidate['adcode']for candidate in prior_resolution['candidates']})
            if not same_resolved:
                boundary=max(intake.city['source_index'],intake.planning_request_index or 0)
                old_index=len(turns)-2 if resolved_mid is None else source_ids.index(resolved_mid)
                if boundary<=old_index:boundary=len(turns)-1
                boundary_mid=source_ids[boundary]
                evidence=intake.sources.get('start_date',[])
                if evidence and all(ref['source_index']<boundary for ref in evidence):facts.pop('start_date',None)
        if planning and resolution['status']=='resolved':
            resolved_mid=source_ids[max(intake.city['source_index'],intake.planning_request_index or 0)]
        if resolution['status']!='resolved':
            state=context(worker,binding,state,dict(authority=self._authority(intake,previous,current_index=len(turns)-1,turns=turns,source_ids=source_ids),status=resolution['status'],city=resolution))
            candidates=resolution['candidates']
            if candidates:
                options='；'.join(c['province']+' '+c['name'] for c in candidates)
                question=('你指的是哪个行政区：'+options+'？' if original.locale=='zh' else
                          'Which administrative destination do you mean: '+options+'?')
            else:question=('还没能确认这个城市，请补充省份和城市名称。' if original.locale=='zh' else
                           'I could not confirm that city. Please share its province and city name.')
            return self._reply(worker,binding,state,question)
        city=CityReference(**resolution['candidates'][0]);worker.lio_city_context=city
        from .lio_weather import CITY_EFFECT
        state=worker._event(binding,state,'effect_committed',CITY_EFFECT+json.dumps(asdict(city),ensure_ascii=False,separators=(',',':')))
        if not planning and intake.intent=='consult':
            context(worker,binding,state,previous if authority!='none'else dict(authority='none',status='consult'))
            return None
        if not planning and intake.intent=='discuss':
            state=context(worker,binding,state,dict(authority='none',status='discussion',city=resolution))
            return self._reply(worker,binding,state,intake.reply)
        authority=self._authority(intake,previous,current_index=len(turns)-1,turns=turns,source_ids=source_ids)
        if booking_unclear:
            state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
            return self._answer(worker,binding,state,original.locale,
                '请明确每项固定安排的名称、日期、时间、谁参加，以及哪一项确实已经预约；尚未保存。',
                'Please name each fixed arrangement, its date, time, participants, and which reservation is confirmed; nothing has been saved.')
        if intake.fixed_detail_ambiguous and not partial:
            state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
            return self._answer(worker,binding,state,original.locale,
                '请说明这条补充针对哪一项固定安排，并使用该安排的名称；尚未保存。',
                'Please name the fixed arrangement this clarification applies to; nothing has been saved.')
        # Older anchors may precede a window gap or a masked message. Do not
        # read behind the mask or assume that a missing correction never happened.
        if refs and intake.extraction and intake.extraction['fields'].get('fixed_items'):
            floor = continuous_source_start([ref['sequence'] for ref in refs] + [binding.message_sequence])
            if floor:
                uncertain = frozenset(
                    i for i in range(len(intake.extraction['fields']['fixed_items']))
                    if any(ref['source_index'] < floor for ref in intake.sources['fixed_items.' + str(i)])
                )
                intake = replace(intake, stale_fixed_dates=intake.stale_fixed_dates | uncertain)
        dropped_fixed=list(intake_aside)   # CJ_LIO_FIXED_PARTIAL_SAVE: fixed items set aside before or by the projection; named
        try:
            fields,checked=fields_for(intake,city,message_id=binding.message_id,run_id=binding.run_id,
                                      source_text='\n'.join(t.text for t in turns))
        except StartDateConflict:
            state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
            return self._answer(worker,binding,state,original.locale,
                '行程开始日与已给的到达日不同，行程范围应从哪一天算起？',
                'The trip start and arrival dates differ. Which date should define the itinerary range?')
        except FixedTimezoneConflict as error:
            # CJ_LIO_FIXED_PARTIAL_SAVE: an item whose timezone is unresolved (often a sightseeing wish the model marked as a
            # fixed appointment, Hong Kong v2 plan2d 2026-12-02 05:00) is set aside and named like any refused item.
            salvaged=salvage_fixed(intake,city,turns,binding) if partial else None
            if salvaged is None:
                state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
                return self._answer(worker,binding,state,original.locale,
                    '这项固定安排的时区与目的地不同或不明确，请确认应使用哪个时区；尚未保存。',
                    'The fixed arrangement has a different or unclear timezone. Please confirm which timezone to use; nothing has been saved.')
            intake,fields,checked,dropped_fixed=salvaged
            logging.getLogger('cj_usage.audit').info('LIO_FIXED_PROJECTION_SALVAGED run_id=%s reason=fixed_timezone kept=%s dropped=%s',
                binding.run_id,len(fields.get('fixed_items',[])),len(dropped_fixed))
        except DateDurationConflict:
            state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
            return self._answer(worker,binding,state,original.locale,
                '起止日期和天数对不上，你想按这个日期范围，还是按说的天数来安排？',
                'The date range and day count do not match. Should I use the date range or the number of days you gave?')
        except (InvalidInput,ValueError) as error:
            salvaged=salvage_fixed(intake,city,turns,binding) if partial else None
            if salvaged is None:
                logging.getLogger('cj_usage.audit').warning(
                    'LIO_PLANNING_PROJECTION_REJECTED run_id=%s code=invalid_planning_fields reason=%s',
                    binding.run_id,projection_reason(error))
                worker.lio_city_context=None
                self._hold_rejected_context(worker,binding,state)
                return None
            intake,fields,checked,dropped_fixed=salvaged
            logging.getLogger('cj_usage.audit').info('LIO_FIXED_PROJECTION_SALVAGED run_id=%s reason=%s kept=%s dropped=%s',
                binding.run_id,projection_reason(error),len(fields.get('fixed_items',[])),len(dropped_fixed))
        if not self.plan_and_save.supports_destination(binding,city):
            state=context(worker,binding,state,dict(authority='none',status='different_destination',city=resolution))
            return self._answer(worker,binding,state,original.locale,
                '这个对话已有另一座城市的行程。请新开对话来规划这趟旅行，保留原行程。',
                'This conversation already has an itinerary for another destination. Start a new conversation for this trip to keep the original itinerary.')
        # Refining an unresolved destination preserves that original request's
        # dates. Changing an already resolved destination does not, even when
        # the model reuses an older homonymous city quote.
        date_boundary=intake.city['source_index']
        prior_city=None if previous is None else previous.get('city')
        if prior_city is not None:
            same_target=any(candidate['adcode']==city.adcode or
                candidate['level']=='province' and candidate['name']==city.province
                for candidate in prior_city['candidates'])
            date_boundary=0 if same_target else (source_ids.index(boundary_mid)if boundary_mid is not None else len(turns)-1)
        elif previous is not None and (previous.get('status')=='needs_city' or (
                planning and previous.get('status')=='needs_details' and previous.get('authority')in ('plan','save')
                and 'city' not in previous.get('facts',{}) and barrier_mid is None)):
            date_boundary=0
        if boundary_mid is not None:date_boundary=max(date_boundary,source_ids.index(boundary_mid))
        if date_boundary:
            boundary_mid=source_ids[date_boundary]
            evidence=intake.sources.get('start_date',[])
            if evidence and all(ref['source_index']<date_boundary for ref in evidence):facts.pop('start_date',None)
            for edge in ('arrival','departure'):
                evidence=intake.sources.get(edge+'.date',[])
                if edge=='arrival'and not evidence:evidence=intake.sources.get('start_date',[])
                if edge=='departure'and not evidence and intake.duration_days is not None:
                    evidence=intake.sources.get('arrival.date',[])or intake.sources.get('start_date',[])
                if evidence and all(ref['source_index']<date_boundary for ref in evidence):
                    fields[edge]['date']=dict(state='missing')
        undated=intake.duration_days is not None and (intake.start_date is None
                or intake.start_date['state']!='known' or fields['arrival']['date']['state']!='known')
        if undated and calendar is None:
            state=context(worker,binding,state,dict(authority=authority,status='plan_preview',city=resolution))
            return self._discuss(worker,binding,state,original.locale,turns,refs,day_count=intake.duration_days,
                           destination=intake.city['query'])
        missing=[]
        if calendar is None and intake.start_date is not None and intake.start_date['state']!='known':missing.append('start_date')
        for edge in ('arrival','departure'):
            if calendar is None and fields.get(edge,{}).get('date',{}).get('state')!='known':missing.append(edge+'.date')
        if not undated and not missing and authority!='none' and self.plan_and_save.planning_window_conflict(binding,fields):
            state=context(worker,binding,state,dict(authority='none',status='different_trip',city=resolution))
            from datetime import date
            window=tuple(fields[edge]['date']['value']for edge in ('arrival','departure'))
            days=(date.fromisoformat(window[1])-date.fromisoformat(window[0])).days+1
            introduction=('新日期与已有行程的安排冲突，原行程和锁定安排先保留。这个对话目前只能对应一份正式行程；下面先讨论另一趟方案，不保存或替换原行程。'
                if original.locale=='zh'else 'These dates conflict with the saved itinerary, so I will keep it and its locked arrangements unchanged. This conversation currently supports one saved itinerary; the following is another proposal for discussion, without saving or replacing the original.')
            return self._discuss(worker,binding,state,original.locale,turns,refs,day_count=days,
                           planning_window=window,introduction=introduction)
        questions=[q for q in checked.get('questions',[]) if q['field']=='fixed_items']
        ordinal_days=intake.duration_days if calendar is not None and undated else None
        complete_fixed=fixed_sources_complete(intake,fields,turns,city,ordinal_days=ordinal_days,bind_unbooked_self=True)
        followup=''
        if partial and not missing and (questions or not complete_fixed or intake.fixed_detail_ambiguous):
            # CJ_LIO_FIXED_PARTIAL_SAVE: each fixed item on its own. The complete ones stay locked arrangements; the others are not
            # put into the saved itinerary (nothing invented, nothing dropped silently) and the answer asks about them.
            kept,pending,uncovered=split_fixed(intake,fields,turns,city,ordinal_days=ordinal_days,bind_unbooked_self=True,
                                               dropped=dropped_fixed)
            pending=[*(item.get('description') for item in dropped_fixed),*pending]
            reduced=keep_fixed(intake,kept)
            try:
                reduced_fields,reduced_checked=fields_for(reduced,city,message_id=binding.message_id,run_id=binding.run_id,
                                                          source_text='\n'.join(t.text for t in turns))
            except (InvalidInput,ValueError,StartDateConflict,FixedTimezoneConflict,DateDurationConflict):
                reduced_fields=None
            if (reduced_fields is not None
                    and not [q for q in reduced_checked.get('questions',[]) if q['field']=='fixed_items']
                    and fixed_sources_complete(reduced,reduced_fields,turns,city,ordinal_days=ordinal_days,
                                               bind_unbooked_self=True,check_coverage=False)):
                logging.getLogger('cj_usage.audit').info('LIO_FIXED_PARTIAL_SAVE run_id=%s kept=%s pending=%s uncovered=%s',
                    binding.run_id,len(kept),len(pending),uncovered)
                intake,fields,questions,complete_fixed=reduced,reduced_fields,[],True
                followup=followup_for(pending,original.locale,unmatched=uncovered or unnamed_aside) if pending or uncovered or unnamed_aside else ''
        elif partial and (dropped_fixed or unnamed_aside) and not missing and not questions and complete_fixed:
            # Every remaining fixed item is complete; the ones the projection refused are still named.
            uncovered=not fixed_declarations_complete(dict(fields,fixed_items=[*fields.get('fixed_items',[]),*dropped_fixed]),turns)
            followup=followup_for([item.get('description') for item in dropped_fixed],original.locale,unmatched=uncovered or unnamed_aside)
        if (partial and not missing and (intake.fixed_detail_ambiguous or questions or not complete_fixed)
                and (intake.extraction or {}).get('fields',{}).get('fixed_items')):
            # CJ_LIO_FIXED_PARTIAL_SAVE, last resort: whatever stopped the fixed items (detail ambiguity, a question, an item
            # that does not check out), set ALL of them aside, save the rest of the plan and name them. Only a plan that is
            # refused even without any fixed item is refused.
            every=list(intake.extraction['fields']['fixed_items'])
            bare=keep_fixed(intake,[])
            try:
                bare_fields,bare_checked=fields_for(bare,city,message_id=binding.message_id,run_id=binding.run_id,
                                                    source_text='\n'.join(t.text for t in turns))
            except (InvalidInput,ValueError) as error:
                logging.getLogger('cj_usage.audit').warning(
                    'LIO_PLANNING_PROJECTION_REJECTED run_id=%s code=invalid_planning_fields reason=%s',
                    binding.run_id,projection_reason(error))
                worker.lio_city_context=None
                self._hold_rejected_context(worker,binding,state)
                return None
            if not [q for q in bare_checked.get('questions',[]) if q['field']=='fixed_items']:
                aside=[*dropped_fixed,*every]
                uncovered=not fixed_declarations_complete(dict(bare_fields,fixed_items=aside),turns)
                logging.getLogger('cj_usage.audit').info('LIO_FIXED_ALL_SET_ASIDE run_id=%s count=%s uncovered=%s',
                    binding.run_id,len(aside),uncovered)
                intake,fields,questions,complete_fixed=bare,bare_fields,[],True
                followup=followup_for([item.get('description') for item in aside],original.locale,unmatched=uncovered or unnamed_aside)
        if intake.fixed_detail_ambiguous:
            # Partial save was not taken (the reduced plan did not check out): the ambiguity still stops it, exactly as without the switch.
            state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
            return self._answer(worker,binding,state,original.locale,
                '请说明这条补充针对哪一项固定安排，并使用该安排的名称；尚未保存。',
                'Please name the fixed arrangement this clarification applies to; nothing has been saved.')
        if missing or questions or not complete_fixed:
            # Which of the three stopped the plan (field names and counts only): Hong Kong v2 retest, 2026-11-28.
            logging.getLogger('cj_usage.audit').info('LIO_PLANNING_NEEDS_DETAILS run_id=%s missing=%s fixed_questions=%s complete_fixed=%s',
                binding.run_id,','.join(sorted(str(field)for field in missing))or'-',len(questions),bool(complete_fixed))
            state=context(worker,binding,state,dict(authority=authority,status='needs_details',city=resolution))
            required=[]
            if any(field in missing for field in ('start_date','arrival.date')):required.append('start_date')
            if 'departure.date'in missing and intake.duration_days is None:required.append('duration_days')
            if questions or not complete_fixed:required.append('fixed_items')
            return self._clarify(worker,binding,state,original.locale,intake.reply,question_fields,required)
        if authority=='none':return self._reply(worker,binding,state,intake.reply)
        state=context(worker,binding,state,dict(authority='none',status='ready_to_publish',city=resolution))
        from .lio_plan_pace import from_needs_fields
        details=PlanningDetails(city.name,fields,None,refs,pace=from_needs_fields(fields),followup=followup)
        state=register(worker,binding,state,details)
        if calendar is not None:
            from datetime import date
            start=fields['arrival']['date']
            start=start['value'] if start['state']=='known' else None
            count=intake.duration_days
            if count is None:
                count=(date.fromisoformat(fields['departure']['date']['value'])-date.fromisoformat(start)).days+1
            return calendar.plan(worker,binding,state,details,original.locale,day_count=count,start_date=start)
        return self.plan_and_save(worker,binding,state,details,original.locale)

    def _clarify_bare_destination(self,worker,binding,state,locale,text,previous):
        if previous is not None or binding.message_sequence!=1:return None
        city=known_destination(text)
        if city is None or self.plan_and_save.has_saved_itinerary(binding):return None
        mid=binding.message_id
        state=self._context(worker,binding,state,dict(authority='none',status='needs_details',
            facts={'city':dict(value=dict(query=city,normalized_name=None,province=None,source_index=0,quote=city),
                sources=[dict(message_id=mid,quote=city)])},
            nonplanning_message_ids=[mid],read_only_data_message_ids=[mid],**_days_asked(binding)))
        return self._clarify(worker,binding,state,locale,'',[],['duration_days'])

    def _discuss(self,worker,binding,state,locale,turns,refs,*,context_rejected=False,**options):
        try:
            return discuss(worker,binding,state,locale,turns,refs,**options)
        except InvalidDiscussionAnswer:
            worker.lio_city_context=None
            if not context_rejected:self._hold_rejected_context(worker,binding,state)
            return None

    def _hold_rejected_context(self,worker,binding,state):
        # Keep rejected fields out of all future planning evidence.
        return self._context(worker,binding,state,dict(authority='none',status='discussion',facts={},
            nonplanning_message_ids=[],authority_barrier_message_id=binding.message_id))

    @staticmethod
    def _previous_city(intake,previous,text):
        if previous is None or previous.get('city') is None:return None
        old=previous['city']
        if len(old['candidates'])!=1:return None
        city=old['candidates'][0]
        same=_normalize(intake.city['query']) in forms(city['name'],city['level'])
        confirmed=(old['status']=='confirmation_required' and re.fullmatch(
            r"\s*(?:yes|correct|that's right|confirm|是|是的|对|对的|没错|确认)[。.!！]?\s*",text,re.I) is not None)
        province=intake.city['province']
        same_province=(province is None or _normalize(province) in forms(city['province'],'province'))
        if province_evidence(forms(city['province'],'province'),(text,)) is False:same_province=False
        if old['status']=='resolved' and same and same_province or confirmed:
            return dict(old,status='resolved')
        return None

    @staticmethod
    def _same_prior_city(intake,previous):
        old=previous.get('city')
        if old is None:
            # Before resolution, keep only the city the completed root adopted.
            adopted=previous.get('facts',{}).get('city',{}).get('value')
            return adopted is not None and _normalize(intake.city['query'])==_normalize(adopted['query'])
        if old.get('status')!='resolved'or len(old.get('candidates',[]))!=1:return False
        city=old['candidates'][0]
        return _normalize(intake.city['query'])in forms(city['name'],city['level'])

    @staticmethod
    def _grant_roots(previous,request_mid):
        """#2951: the request messages a planning grant leans on, so erasing one revokes it (`_without_erased`): the
        ones the previous grant leaned on, and this turn's request. A grant carried from a context recorded before the
        field existed has an unknown root: this turn's request alone when there is one (erasing it revokes, as only
        more is revoked), else None and the field stays absent."""
        carried=()
        if previous is not None and previous.get('authority','none')!='none':
            carried=previous.get('authority_source_message_ids')
            if carried is None:return None if request_mid is None else [request_mid]
        return list(dict.fromkeys([*carried,*([request_mid]if request_mid is not None else [])]))

    @staticmethod
    def _with_grant(value,roots):
        """The context to store: a grant records its roots; no grant, or an unknown root, records none."""
        value={key:item for key,item in value.items()if key!='authority_source_message_ids'}
        if value.get('authority','none')!='none'and roots is not None:
            value=dict(value,authority_source_message_ids=list(roots))
        return value

    @staticmethod
    def _authority(intake,previous,*,current_index=None,turns=(),source_ids=()):
        if intake.intent=='cancel' or intake.publication_hold or publication_held(intake.current_request):return 'none'
        # Publication still requires a traveler request, not a model label.
        # The semantic request is separate from facts mentioned in consultation.
        request_index=intake.planning_request_index
        uncompleted=set()if previous is None else set(previous.get('uncompleted_request_message_ids',[]))
        excluded=set()if previous is None else set(previous.get('nonplanning_message_ids',[]))
        if request_index is not None and source_ids[request_index]in uncompleted|excluded:return 'none'
        # Uncompleted text can supply checked data, never an execution root or
        # permission to transfer an earlier request to a different destination.
        # A later completed root that already adopted that DATA keeps its own
        # positive grant for short parameter replies, for its own destination.
        if (intake.city is not None and source_ids[intake.city['source_index']]in uncompleted
                and request_index!=current_index and not (request_index is not None
                    and request_index>intake.city['source_index'] and previous.get('authority','none')!='none'
                    and NationalLioPlanning._same_prior_city(intake,previous))):return 'none'
        barrier=None if previous is None else previous.get('authority_barrier_message_id')
        if request_index is not None and barrier is not None and request_index<=source_ids.index(barrier):return 'none'
        request=None if request_index is None else turns[request_index].text
        explicit=request is not None and PUBLICATION_REQUEST.search(request)is not None
        # A harmless intervening reply may change the display status. It does
        # not revoke an original refusal or create a fresh publication grant.
        denied=barrier is not None or previous is not None and previous.get('status')in AUTHORITY_BARRIERS
        fresh_fact=any(ref['source_index']==request_index for ref in intake.sources.get('duration_days',[]))
        destination=(request is not None and intake.city is not None
            and intake.city['source_index']==request_index and destination_request(request,intake.city['query']))
        readonly_sources=()if previous is None else previous.get('read_only_data_message_ids',())
        # A duration can complete a read-only outline. A new grant still needs an affirmative request.
        current_trip=(intake.city is not None and source_ids[intake.city['source_index']]not in readonly_sources
            and (destination or intake.duration_days is not None and fresh_fact))
        if request is not None and not publication_held(request)and (explicit or current_trip):
            if not denied or explicit and (request_index==current_index or barrier is not None and request_index>source_ids.index(barrier)):
                return 'save'if intake.intent=='save'else'plan'
        if previous is not None and previous.get('status')in ('needs_city','needs_details','ambiguous','confirmation_required','not_found','plan_preview'):
            return previous['authority']
        return 'none'

    def _clarify(self,worker,binding,state,locale,reply,question_fields,missing,*,arrival=None):
        # Preserve the model's natural wording when it asks exactly what is
        # missing. The host repairs omissions/repeated known fields, not style.
        if set(question_fields)==set(missing):
            if missing!=['duration_days']or reply.count('?')+reply.count('？')<=1:
                return self._reply(worker,binding,state,reply)
            logging.getLogger('cj_usage.audit').info(
                'LIO_CLARIFICATION_REPAIRED run_id=%s field=duration_days reason=multiple_questions',binding.run_id)
        zh={'city':'想去哪个城市？','duration_days':'你打算玩几天？','start_date':'你打算哪天开始？','party_size':'一共几个人出行？',
            'fixed_items':'固定安排谁参加、哪天以及开始和结束时间分别是什么？'}
        en={'city':'Which city would you like to visit?','duration_days':'For how many days?',
            'start_date':'What date should this trip start?','party_size':'How many people are traveling?',
            'fixed_items':'For the fixed arrangement, who is attending, on which day, and at what start and end times?'}
        if arrival is not None and arrival['state']=='known':
            zh['start_date']='已记录你在'+arrival['value']+'到达，行程也从这天开始吗？'
            en['start_date']='You specified arrival on '+arrival['value']+'. Should the itinerary start on that same day?'
        prompts=zh if locale=='zh'else en
        return self._reply(worker,binding,state,(''if locale=='zh'else' ').join(prompts[field]for field in missing))

    @staticmethod
    def _context(worker,binding,state,value):
        return worker._event(binding,state,'effect_committed',CONTEXT+json.dumps(value,ensure_ascii=False,separators=(',',':')))

    @staticmethod
    def _reply(worker,binding,state,text,*,collect_memory=False):
        state=worker._event(binding,state,'text_delta',text)
        publish_memory=(worker.lio_memory.extract(worker,binding)
                        if collect_memory and worker.lio_memory is not None else None)
        state=worker._event(binding,state,'completed')
        if publish_memory is not None:publish_memory()
        return state

    def _answer(self,worker,binding,state,locale,zh,en):
        return self._reply(worker,binding,state,zh if locale=='zh' else en)
