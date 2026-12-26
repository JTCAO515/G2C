"""Nationwide Lio planning intake over original MESSAGE/RUN/NEEDS authorities."""
from dataclasses import asdict,replace
from datetime import datetime,timezone,timedelta
from hashlib import sha256
import json
import logging
import re
import unicodedata
from zoneinfo import ZoneInfo

from cj_agent.lio_intake_optional_schema import SYSTEM as FACTS_SYSTEM,OptionalIntake
from cj_message.demo_dialogue import LIO_VERSION, LIO_VERSION_V3
from cj_message.domain import Command,Unavailable
from cj_message.lio_context import answer_prompt,self_description,greeting_reply,CAPABILITY_PATTERN
from cj_message.lio_plan_needs import BOUND_EFFECT
from cj_needs.domain import InvalidInput

from .lio_city import CityReference,forms,_normalize
from .lio_sourced_intake import BookingSourceUnclear
from .lio_positive_trip import _KNOWN_CITIES,destination_query,destination_request,known_city_term,known_destination,supports
from .lio_flow_intake import (
    ReadOnlyPlanningData,ReadOnlyPlanningQuestion,parse_flow,
    _META_REQUEST,_META_SUFFIX,_SOURCE_BREAK,_quoted_data_spans,
)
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
# #3415 (scheme a): default-HOLD structural allowlist. Any write-like wording outside
# verified quoted data, nonpersistent idioms, or non-command references holds publication
# unless every paired aside and every clause full-matches an unconditional bare save or a
# closed benign non-write clause. No blacklist fall-through can authorize a write.
_WRITE_TRIGGER=re.compile(
    _WRITE.pattern
    +r'|\b(?:record|bookmark)(?:s|ed|ing)?\b'
    +r'|\b(?:archiv|fil)(?:e|es|ed|ing)\b'
    +r'|\bcommit(?:s|ted|ting)?\b'
    +r'|\bpin(?:s|ned|ning)?\b'
    +r'|\blog(?:s|ged|ging)?\b'
    +r'|\badd(?:s|ed|ing)?\s+(?:(?:it|this|(?:this|the|my)\s+(?:trip|plan|itinerary))\s+)?to\b',re.I)
_ZH_PUT_VERB=re.compile(r'(?:添加|加入|记录|收藏|收录|同步|上传|登记|移动|复制|插入|导入|归档|(?<!参)加|添|(?<!开)(?<!播)放|记|移|(?<!出)发|存|写)(?:进去|上去|入|到|进|至|于|在)')
_ZH_WRITE_INTO=_ZH_PUT_VERB
_ZH_WRITE_TARGET=re.compile(r'行程|日程|日历|账户|账号|云端|计划|方案|trips?',re.I)
_ZH_PREPOSED_TARGET=re.compile(
    r'(?:(?:在|往|进|到)\s*)?(?:我(?:们)?(?:的)?|已保存的|这(?:个|份)?|那(?:个|份)?)?'
    r'(?:行程|日程|日历|账户|账号|云端|计划|方案)(?:里|中|内|上)?')
_ZH_PREPOSED_BODY=(
    r'(?:(?:把|将)[^，,。！？.!?\n;；把将]{1,12})?'
    r'(?:添加|加入|放入|放进|放到|放至|记入|记进|记到|写入|写进|写到|写至|存入|存进|存到|存至|'
    r'移动|移入|移进|移到|移至|复制|插入|导入|导出|同步|上传|登记|收藏|收录|发送|发到|发进|归档|记录|保存|保留|'
    r'(?<!参)加|添|(?<!开)(?<!播)放|记|写|存|移|(?<!出)发|贴|塞)'
    r'(?:上去|进去|进来|出来|下来|过去|过来|上|下|入|进|到|至|在|着|掉|好|完|了|吧|一下|过)?')
_ZH_PREPOSED_VERB=re.compile(
    rf'(?:(?:先别|先不(?:要|用|必)?|别|不要|暂不(?:要)?|不用|暂缓|不|先|再){_ZH_PREPOSED_BODY}'
    rf'|(?:就|给我|帮我)?{_ZH_PREPOSED_BODY}'
    r'(?=$|[，,。！？.!?\s这那它吗呢吧啊了]|一下))')
_ZH_WRITE_SENT_BREAK=re.compile(r'[。！？.!?\n;；]')
_DENIAL=re.compile(r"\b(?:no|not|never|without)\b|n't\b|不要|不用|不必|无需|不想|不可|不能|别|勿|禁止|不|没|未",re.I)
_APPROVAL=re.compile(r'\b(?:permission|consent(?:ed)?|agreed?|authori[sz](?:ation|ed?)|approval|approved?|confirm(?:ed|ation)?)\b|授权|同意|许可|确认|批准|允许|确定(?=[^。！？,，；;]{0,16}(?:行程|计划))',re.I)
_ASK_USER=re.compile(r'\b(?:ask(?:ing)?|check(?:ing)? with|consult(?:ing)?)\s+(?:me|us)\b|(?:询问|问问?|征询)(?:一下|过)?我(?:们)?',re.I)
_MEDIA_OBJECT=re.compile(
    r'\s*(?:(?:(?:my|our|the|these|those|any|your)\s+)*(?:photos?|pictures?|images?|videos?|files?)\b'
    r'|(?:我的|这些|这张|任何)?(?:照片|图片|相片|视频|文件))(?=\s*(?:$|[。.!！?？,，;；]))',re.I)
_NON_COMMAND_WRITE=re.compile(
    r'\b(?:apple|grocery|book|department|convenience)\s+store\b'
    r'|\bstore\s+(?:luggage|bags?|suitcases?)\b'
    r'|(?P<saved_en>\bsaved\s+(?:trips?|itinerar(?:y|ies)|plans?|maps?|places?)\b)'
    r'|(?P<saved_zh>已保存的(?:行程|日程|计划|地图|地点|攻略|方案))'
    r'|(?<!保)存(?='+_MEDIA_OBJECT.pattern+r')',re.I)
_EN_PUT_VERB=re.compile(
    r'\b(?:add|bookmark|insert|append|attach|record|upload|sync)(?:s|ed|ing)?\b'
    r'|\b(?:plac|archiv|fil|includ|mov|stor|writ)(?:e|es|ed|ing)\b'
    r'|\bsav(?:e|es|ing)\b'
    r'|\b(?:put(?:s|ting)?|keep(?:s|ing)?|kept|stick(?:s|ing)?|drop(?:s|ped|ping)?|push(?:es|ed|ing)?|wrote|written)\b'
    r'|\b(?:commit(?:s|ted|ting)?|pin(?:s|ned|ning)?|log(?:s|ged|ging)?)\b'
    r'|\bcop(?:y|ies|ied|ying)\b',re.I)
_EN_PUT_OBJ_VERB=re.compile(
    r'\b(?:put(?:s|ting)?|keep(?:s|ing)?|kept|'
    r'sync(?:s|ed|ing)?|upload(?:s|ed|ing)?|cop(?:y|ies|ied|ying)|append(?:s|ed|ing)?|'
    r'insert(?:s|ed|ing)?|includ(?:e|es|ed|ing)|writ(?:e|es|ing)|wrote|written|'
    r'mov(?:e|es|ed|ing)|push(?:es|ed|ing)?|drop(?:s|ped|ping)?|'
    r'attach(?:es|ed|ing)?|plac(?:e|es|ed|ing)|stick(?:s|ing)?)\b',re.I)
_EN_PUT_TARGET_PHRASE=re.compile(
    r'\b(?:(?:in|into|to|onto|on)\s+(?:(?:my|our|the|this|that|a|an)\s+)?(?:saved\s+)?'
    r'(?:trips?|itinerar(?:y|ies)|plans?|account|calendar))\b'
    r'(?!\s+(?:bags?|luggage|suitcases?|backpacks?|packs?|gear|kits?|insurance|budget|costs?|clothes|clothing|essentials?|money|cash|cards?|passports?|shoes)\b)',
    re.I)
_STANDALONE_EN_INFO_QUESTION=re.compile(
    r'\s*(?:what|where|how)\s+(?:can|could|should|do)\s+(?:i|we)\s+[^.!?\n;；?？]+[?？]\s*',re.I)
_STANDALONE_EN_NONWRITE_QUESTION=re.compile(
    r'\s*(?:can|could|may)\s+(?:i|we)\s+push\s+(?:(?:my|our|the|this|that)\s+)?'
    r'(?:flight|train|booking|reservation|check-?in|departure|arrival)\s+to\s+'
    r'(?:tomorrow|today|later|next\s+\w+|yesterday|\d{4}-\d{2}-\d{2})\s+'
    r'(?:on|in)\s+(?:(?:my|our|the)\s+)?calendar[?？]\s*',re.I)
_STANDALONE_EN_INFO_GUARD=re.compile(
    r'\b(?:until|unless|wait(?:ing)?|hold|later|tomorrow|yet|only|defer(?:red|ring)?|skip|avoid|refrain|'
    r'before|approv(?:e|ed|al)|once|when|after|pending)\b',re.I)
_READONLY_SAVED_QUERY=re.compile(
    r'\s*(?:(?:can|could|may)\s+(?:i|we)\s+(?:see|view|check|look\s+at|open|show|find|read)\s+(?:my|our|the)\s+'
    r'saved\s+(?:trips?|itinerar(?:y|ies)|plans?|maps?|places?)'
    r'(?:\s+before\s+(?:deciding|(?:i|we)\s+decide))?'
    r"|(?:show\s+me|list|what(?:'s|\s+is|\s+are)\s+in)\s+(?:my|our|the)\s+"
    r'saved\s+(?:trips?|itinerar(?:y|ies)|plans?|maps?|places?)'
    r'|(?:你能?|可以|请)?(?:帮我|给我)?(?:看(?:一下|看)|查看|打开|查一下)\s*(?:我(?:们)?(?:的)?)?'
    r'已保存的(?:行程|日程|计划|地图|地点|攻略|方案)(?:吗)?'
    r'|(?:我(?:们)?(?:的)?)?已保存的(?:行程|日程|计划|地图|地点|攻略|方案)(?:里|中)?有什么)[?？。.!！\s]*',re.I)
_MASK_DEFER_CUE=re.compile(
    r'\b(?:wait(?:ing)?|until|unless|later|tomorrow|yet|before|after|only|defer(?:red|ring)?|hold|skip|avoid|refrain|'
    r'never|nobody|nothing|ok|okay|go[- ]ahead|review)\b'
    r'|先别|先不|先放|先问|等(?:我|一下|到)|稍后|晚点|回头|明天再|暂缓|缓缓|之后再|过目|再议|免了|只有|加上',re.I)
_MASK_SENT_BREAK=re.compile(r'[。！？.!?;；\n]')
_QUOTE_CLOSE={'“':'”','「':'」','『':'』','‘':'’','"':'"',"'":"'"}
_QUOTE_CHARS=frozenset(('"',"'",'“','”','「','」','『','』','‘','’'))
_UNCLOSED_QUOTE_CUE=re.compile(
    r'\b(?:wait|hold|later|tomorrow|before|after|until|unless|when|only|decide[sd]?|deciding|'
    r'think(?:ing)?|consider(?:ing)?|say(?:s|ing)?|said|signal|second|moment|yet|still|maybe|'
    r'might|pending|review|glance|go[- ]ahead|ok|okay|if|defer\w*|pause|stop|cancel\w*)\b'
    r'|等|稍后|晚点|回头|明天|先给|先别|先不|先放|先问|过目|再说|再想|想想|再定|暂缓|缓缓|'
    r'除非|如果|假如|假设|要是|一旦|只有|直到|之前|之后|以后|再|还没|没定|未定|决定|考虑|斟酌|犹豫|说好|允许|同意|批准',re.I)


def _has_en_put_into_target(text):
    if _EN_PUT_OBJ_VERB.search(text) is None or _EN_PUT_TARGET_PHRASE.search(text) is None:
        return False
    is_info=_STANDALONE_EN_INFO_QUESTION.fullmatch(text) is not None
    is_nonwrite=not is_info and _STANDALONE_EN_NONWRITE_QUESTION.fullmatch(text) is not None
    if ((is_info or is_nonwrite)
            and _WRITE_TRIGGER.search(text) is None
            and _DENIAL.search(text) is None
            and _APPROVAL.search(text) is None
            and _ASK_USER.search(text) is None
            and (is_nonwrite or _STANDALONE_EN_INFO_GUARD.search(text) is None)):
        return False
    for sent in _MASK_SENT_BREAK.split(text):
        if _EN_PUT_OBJ_VERB.search(sent) is not None and _EN_PUT_TARGET_PHRASE.search(sent) is not None:
            return True
    return False


def _has_zh_write_into_target(text):
    has_fwd=_ZH_WRITE_INTO.search(text) is not None
    has_rev=_ZH_PREPOSED_TARGET.search(text) is not None
    if not has_fwd and not has_rev:return False
    for sent in _ZH_WRITE_SENT_BREAK.split(text):
        if has_fwd:
            found=_ZH_WRITE_INTO.search(sent)
            if found is not None and _ZH_WRITE_TARGET.search(sent,found.end()) is not None:
                return True
        if has_rev:
            target=_ZH_PREPOSED_TARGET.search(sent)
            if target is not None and _ZH_PREPOSED_VERB.search(sent,target.end()) is not None:
                return True
    return False


def _has_write_trigger(text):
    return (_WRITE_TRIGGER.search(text) is not None
            or _has_en_put_into_target(text)
            or _has_zh_write_into_target(text))


def _is_closed_quote_span(text,start,end):
    if end-start<2 or text[start] not in _QUOTE_CLOSE:return False
    stack=[]
    for idx in range(start,end):
        ch=text[idx]
        if ch in ("'",'’') and idx>0 and idx+1<len(text) and text[idx-1].isalnum() and text[idx+1].isalnum():continue
        if idx>0 and text[idx-1]=='\\' and ch in ('"',"'",'“','”','「','」','『','』','‘','’'):continue
        if stack and ch==stack[-1]:
            stack.pop()
            if not stack:
                return idx==end-1
        elif ch in _QUOTE_CLOSE:
            stack.append(_QUOTE_CLOSE[ch])
    return False


def _mask_non_command_write(text):
    if _NON_COMMAND_WRITE.search(text) is None:
        return text
    if _READONLY_SAVED_QUERY.fullmatch(text) is not None:
        return _NON_COMMAND_WRITE.sub(lambda m:' '*len(m[0]),text)
    return _NON_COMMAND_WRITE.sub(
        lambda m:m[0] if (m.group('saved_en') or m.group('saved_zh')) else ' '*len(m[0]),
        text)

_EN_OTHER_HEAD=(r'(?:hotels?|rooms?|accommodation|reservations?|bookings?|flights?|trains?|tickets?|visas?|orders?|'
                r'payments?|charges?|ferr(?:y|ies)|airport transfers?|bus(?:es)?|shuttles?)')
_ZH_OTHER_HEAD=(r'(?:酒店|住宿|客房|入住|预订|订单|航班|高铁票?|车票|机票|门票|火车|渡轮|巴士|票|签证|付款|支付|扣款)')
_EN_OTHER_MOD=r'(?:early|return|connecting|evening|overnight|morning|afternoon|hotel|flight|train|airport|trip)'
_EN_OTHER_NP=(r'(?:(?:(?:my|our|the|a|an|this|that|these|those)\s+)?'
              rf'(?:{_EN_OTHER_MOD}\s+){{0,2}}{_EN_OTHER_HEAD}'
              r'(?:\s+(?:confirmation|booking|payment))?'
              r'(?:\s+(?:to\s+[a-z]+|for\s+(?:(?:my|our|the|this|that)\s+)?(?:trip|itinerary|plan)))?)')
_EN_OTHER_LIST=rf'(?:{_EN_OTHER_NP}(?:\s*(?:,\s*(?:(?:and|or|nor)\s+)?|\s+(?:and|or|nor)\s+){_EN_OTHER_NP})*)'
_ZH_OTHER_NP=(r'(?:(?:(?:我(?:们)?的|这(?:个|份|笔|家|张|次|些|班)|那(?:个|份|笔|家|张|次|些|班)|'
              r'[这那]次行程(?:里|中)的?|本次?行程(?:里|中)的?|回程的?|返程的?|明早的|明晚的|入住的?))?'
              +rf'{_ZH_OTHER_HEAD}(?:的(?:费用|时间|日期|预订|安排)|日期)?)')
_ZH_OTHER_LIST=rf'(?:{_ZH_OTHER_NP}(?:[、，,或和与及]+{_ZH_OTHER_NP})*)'
_EN_CONSTRAINT_NOUN=(r'(?:museums?|temples?|parks?|shopping|crowds?|queues?|subway(?:\s+rides?)?|taxis?|metro|buses?|'
                     r'pork|beef|meat|seafood|fish|spicy|alcohol|gluten|nuts?|dair(?:y|ies)|stairs|hiking|'
                     r'too\s+early|too\s+late|photos?|far|long)')
_ZH_CONSTRAINT_ITEM=(r'(?:去博物馆|坐地铁|安排地铁|参观|太早出门|早起|走太远|爬楼梯|吃辣|吃肉|吃海鲜|喝酒|拍照)')

# Paired aside patterns: single-pass stack parser scans only delimiters and sentence breaks.
_SENTENCE_SPLIT=re.compile(r'[。！!\n;；]|(?<!\.)\.(?!\.)')
_ASIDE_TOKEN=re.compile(r'——|––|[()（）—–\n。！!？?;；]')
_BENIGN_ASIDE=re.compile(
    r'\s*(?:still|as\s+yet|early|return|please|more\s+importantly|the\s+return\s+leg|'
    rf'(?:or|and)\s+{_EN_OTHER_NP}|'
    rf'或(?:者)?\s*{_ZH_OTHER_NP}|明早的|明晚的预订|明日抵达|明天抵达|坦白说)\s*',re.I)

# Controlled destination whitelist unified with lio_positive_trip._KNOWN_CITIES (no arbitrary wildcards).
_EN_CITY_ALT='(?:'+'|'.join(re.escape(c) for c in sorted((c for c in _KNOWN_CITIES if c.isascii()),key=len,reverse=True))+')'
_ZH_CITY_ALT='(?:'+'|'.join(re.escape(c) for c in sorted((c for c in _KNOWN_CITIES if not c.isascii()),key=len,reverse=True))+')'

# Unconditional bare save commands (fullmatch only; zero unknown trailing/leading words or modifiers).
_EN_SAVE_CORE=(
    rf'(?:save|store)\s+(?:it|this|(?:this|the|my)\s+(?:{_EN_CITY_ALT}\s+)?(?:trip|plan|itinerary))'
    r'(?:\s+(?:to|in)\s+(?:my\s+account|my\s+trips|the\s+trips\s+tab|(?:my\s+|the\s+)?(?:trips?|itinerary)(?:\s+tab)?))?'
    r'|(?:save|store)\s+(?:it\s+|this\s+)?(?:to|in)\s+(?:my\s+|the\s+)?(?:trips?|itinerary)(?:\s+tab)?')
_EN_SAVE_TAIL=r'(?:\s+(?:for\s+me|for\s+us|please|now|right\s+now|immediately|anyway|too))*'
_EN_SAVE_LEAD=r'(?:(?:and|then|so|just|please|now|also|anyway)\s+)*'
_EN_BARE_SAVE=re.compile(
    rf'{_EN_SAVE_LEAD}(?:{_EN_SAVE_CORE}){_EN_SAVE_TAIL}'
    rf'|{_EN_SAVE_LEAD}plan\s+and\s+save\s+(?:it|this|(?:this|the|my)\s+(?:{_EN_CITY_ALT}\s+)?(?:trip|plan|itinerary)){_EN_SAVE_TAIL}'
    rf'|(?:please\s+)?plan\s+and\s+save\s+(?:(?:a|an)\s+)?(?:one[- ]day|full[- ]day|a\s+full\s+day|full\s+day|day)\s+'
    rf'(?:(?:trip|itinerary)\s+)?(?:to|in)\s+{_EN_CITY_ALT}'
    rf'(?:\s+on\s+(?:usd|rmb|cny|eur|gbp)\s+\d+\s+a\s+day)?{_EN_SAVE_TAIL}'
    rf"|don't\s+forget\s+to\s+(?:{_EN_SAVE_CORE}){_EN_SAVE_TAIL}",re.I)

_ZH_SAVE_CORE=(
    rf'(?:把(?:这份|这个|我的)?(?:{_ZH_CITY_ALT})?行程)?'
    rf'保存(?:(?:这份|这个|我的)?(?:{_ZH_CITY_ALT})?行程|到(?:我的)?\s*(?:行程|trips?)(?:页|里)?)?(?:一下|吧)?')
_ZH_SAVE_LEAD=r'(?:(?:请|麻烦|现在|直接|立即|马上|就|那就|并|并且|然后)\s*)*'
_ZH_TRIP_TARGET=r'(?:(?:不去|不坐|不要安排)[\u4e00-\u9fff]{1,6}的?)?[\u4e00-\u9fff]{0,8}(?:(?:一|1)[日天]游|行程|旅行|旅游|攻略)'
_ZH_BARE_SAVE=re.compile(
    rf'{_ZH_SAVE_LEAD}{_ZH_SAVE_CORE}'
    rf'|(?:请\s*)?(?:帮我|给我|帮我们)?(?:规划|安排|设计|做){_ZH_TRIP_TARGET}\s*(?:并|并且|然后)\s*{_ZH_SAVE_LEAD}{_ZH_SAVE_CORE}'
    rf'|(?:请\s*)?(?:帮我|给我|帮我们)?(?:规划|安排|设计|做)(?:并|并且)保存{_ZH_TRIP_TARGET}'
    rf'|别(?:忘了|忘记|忘)\s*{_ZH_SAVE_CORE}',re.I)

_WAIVER_CLAUSE=re.compile(
    r"(?:(?:there's\s+)?no\s+need\s+to|don't\s+need\s+to|you\s+needn't)\s+(?:ask|check\s+with)\s+(?:me|us)(?:\s+(?:first|again))?"
    r'|(?:不用|无需|不必)(?:再|先)?(?:问|询问)(?:一下)?我(?:们)?',re.I)

_PLAN_CLAUSE=re.compile(
    rf'(?:please\s+)?plan\s+(?:a\s+|an\s+)?(?:one[- ]day|full[- ]day|full\s+day|day)\s+'
    rf'(?:(?:{_EN_CITY_ALT}\s+)?(?:trip|itinerary)\s*)?(?:(?:to|in)\s+{_EN_CITY_ALT})?'
    rf'(?:\s+(?:without\s+{_EN_CONSTRAINT_NOUN}|with\s+no\s+{_EN_CONSTRAINT_NOUN}|on\s+(?:usd|rmb|cny|eur|gbp)\s+\d+\s+a\s+day))*'
    rf'|(?:请\s*)?(?:帮我|给我|帮我们)?(?:规划|安排|设计|做){_ZH_TRIP_TARGET}',re.I)

_SIMPLE_BENIGN_CLAUSE=re.compile(
    r'(?:we|i)\s+arrive\s+(?:tomorrow|today|on\s+\d{4}-\d{2}-\d{2})'
    r'|please|请'
    r'|translate\s+into\s+chinese|请?翻译'
    rf'|(?:{NUMBER})\s+days?'
    r'|starting\s+\d{4}-\d{2}-\d{2}'
    rf'|(?:{NUMBER})\s+(?:person|people)'
    rf'|(?:{NUMBER})[天日]'
    r'|\d{4}-\d{2}-\d{2}(?:开始|出发)'
    rf'|(?:{NUMBER})(?:个人|人)'
    r'|(?:我们|我)?(?:明天|今天)(?:抵达|到达)'
    r'|一天吃[一二两三四]顿(?:饭)?',re.I)

_CONSTRAINT_CLAUSE=re.compile(
    rf'(?:but\s+|and\s+)?(?:no|not|without)\s+{_EN_CONSTRAINT_NOUN}(?:\s+(?:today|please|right\s+now|now))?'
    rf'|(?:i|we)\s+(?:don\'t|do\s+not|can\'t|cannot)\s+(?:eat|drink|walk(?:\s+far)?|climb(?:\s+stairs)?|stand(?:\s+long)?|include|visit|take|ride|go\s+to)(?:\s+{_EN_CONSTRAINT_NOUN})*'
    rf'|(?:but\s+)?(?:don\'t|do\s+not)\s+(?:include|visit|take|ride|go\s+to)\s+{_EN_CONSTRAINT_NOUN}(?:\s+(?:right\s+now|now|yet|today))?'
    rf'|(?:i|we)\s+(?:haven\'t|have\s+not)\s+booked\s+{_EN_OTHER_NP}(?:\s+yet)?'
    rf'|{_EN_OTHER_NP}\s+(?:isn\'t|is\s+not|hasn\'t\s+been|has\s+not\s+been)\s+booked(?:\s+yet)?'
    rf'|(?:不过|但是?|现在|今天)*?(?:不要|不|别){_ZH_CONSTRAINT_ITEM}'
    rf'|(?:我不|我不能|我不想)(?:吃辣|吃肉|吃海鲜|喝酒|走太远|爬楼梯|去博物馆|坐地铁)',re.I)

_OTHER_MATTER_CLAUSE=re.compile(
    rf'(?:i|we)\s+have\s+(?:a|the|my|our)\s+{_EN_OTHER_NP}'
    rf'|(?:after\s+(?:breakfast|lunch|dinner)\s+)?(?:i|we)(?:\'ll|\s+will)?\s+confirm\s+{_EN_OTHER_NP}'
    rf'|(?:i|we)\s+need\s+to\s+confirm\s+{_EN_OTHER_NP}'
    rf'|(?:i|we)\s+will\s+pay\s+once\s+(?:i|we)\s+confirm\s+it'
    rf'|{_EN_OTHER_LIST}\s+(?:is|are|has|have)(?:n\'t|\s+not)?\s+(?:yet\s+)?(?:still\s+)?(?:been\s+)?'
    rf'(?:pending(?:\s+approval)?|awaiting\s+approval|not\s+ready\s+yet|(?:confirmed|approved|booked)(?:\s+(?:yet|with\s+{_EN_OTHER_NP}))?)'
    rf'|neither\s+{_EN_OTHER_NP}\s+nor\s+{_EN_OTHER_NP}\s+(?:has|have)\s+been\s+confirmed'
    rf'|(?:(?:and|nor)\s+)*neither\s+(?:is|has|have)\s+{_EN_OTHER_NP}'
    rf'|nor\s+(?:is|has|have)\s+{_EN_OTHER_NP}(?:\s+(?:confirmed|approved))?'
    rf'|(?:nor\s+)?(?:do|have)\s+(?:i|we)\s+(?:not\s+)?(?:yet\s+)?(?:confirm(?:ed)?|approv(?:e|ed)|authori[sz](?:e|ed)|agree(?:d)?(?:\s+(?:with|to))?|consent(?:ed)?(?:\s+to)?)\s+{_EN_OTHER_LIST}(?:\s+yet)?'
    rf'|(?:i|we)(?:\'ve|\s+have(?:n\'t|\s+not)|\s+do(?:n\'t|\s+not))\s+(?:not\s+)?(?:yet\s+)?'
    rf'(?:confirm(?:ed)?|approv(?:e|ed)|authori[sz](?:e|ed)|agree(?:d)?(?:\s+(?:with|to))?|consent(?:ed)?(?:\s+to)?)\s+'
    rf'(?:neither\s+{_EN_OTHER_NP}\s+nor\s+{_EN_OTHER_NP}|{_EN_OTHER_LIST})(?:\s+yet)?'
    rf'|(?:i|we)\s+(?:approve|confirm)\s+neither\s+{_EN_OTHER_NP}\s+nor\s+{_EN_OTHER_NP}'
    rf'|确认了\s*{_ZH_OTHER_LIST}'
    rf'|{_ZH_OTHER_LIST}(?:还在等待确认|暂未确认|尚未确认|还没有确认|还没确认|还没有被批准|还没有获批|都还没有确认|也还没确认)'
    rf'|(?:我(?:们)?)?(?:还没|还没有|尚未|暂未|不)(?:确认|同意|授权|批准)(?:过)?{_ZH_OTHER_LIST}',re.I)

_OTHER_CONTINUATION=re.compile(rf'{_ZH_OTHER_NP}也是',re.I)

_EN_NONWRITE_ACT=(
    r'(?:(?:(?:(?:should|may|will|can)\s+(?:i|we|you)|(?:i|we)\'ll|(?:i|we)\s+will|please|you)\s+)*'
    r'(?:check(?:ing)?\s+in|visit(?:ing)?\s+(?:the\s+)?museum|'
    r'book(?:ing)?(?:\s+(?:(?:a|my|the|our)\s+)?(?:hotel|flight|tickets?))?|'
    r'buy(?:ing)?\s+tickets?|collect(?:ing)?\s+(?:the\s+)?order|'
    r'apply(?:ing)?\s+for\s+(?:a\s+|the\s+)?tickets?|issu(?:e|ing)\s+(?:the\s+)?tickets?|'
    r'pay(?:ing)?)(?:\s+(?:before\s+noon|today|later))?)')
_ZH_NONWRITE_ACT=(
    r'(?:(?:(?:我(?:们)?(?:会)?|请)\s*)?(?:再|才能|才可以|可以)?(?:去)?'
    r'(?:入住|参观|去博物馆|博物馆|买门票|买票|订机票|订票|预订酒店|付款|出发|取货|安排出行))')
_EN_COND=(
    r'(?:(?:only\s+)?(?:after|once|when|until)\s+(?:i|we)\s+(?:have\s+)?'
    rf'(?:confirm(?:ed)?|give\s+my\s+approval|approve)(?:\s+{_EN_OTHER_NP})?'
    rf'|until\s+{_EN_OTHER_NP}\s+is\s+(?:confirmed|approved)'
    rf'|(?:please\s+)?wait\s+(?:until|for)\s+(?:(?:my|the)\s+)?(?:{_EN_OTHER_NP}\s+(?:is\s+(?:confirmed|approved)|confirmation)|payment\s+confirmation|me\s+to\s+confirm\s+{_EN_OTHER_NP}|my\s+confirmation|i\s+approve)'
    r'|(?:please\s+)?ask\s+(?:me(?:\s+first)?|for\s+my\s+permission)'
    r'|get\s+my\s+(?:approval|permission)'
    r'|only\s+after\s+that'
    rf'|before\s+(?:you\s+)?(?:paying|booking(?:\s+{_EN_OTHER_NP})?|checking\s+in|buying\s+tickets?|visiting\s+(?:the\s+)?museum|collecting\s+(?:the\s+)?order|check\s+in|book\s+{_EN_OTHER_NP}|visit\s+(?:the\s+)?museum|collect\s+(?:the\s+)?order))')
_ZH_COND=(
    rf'(?:(?:只有|等到|等)?(?:确认)?(?:{_ZH_OTHER_NP}|我)(?:明确)?(?:确认|同意)?(?:{_ZH_OTHER_NP})?(?:之后|后)'
    rf'|(?:只有|等到|等)?(?:确认)(?:{_ZH_OTHER_NP})?(?:之后|后))')
_ZH_ASK_BEFORE_NONWRITE=(
    r'(?:(?:请?在?)?(?:付款|入住|买票|订票|订机票|预订酒店|出发|参观|取货)'
    r'(?:时|前|之前)(?:,\s*)?(?:要|请)?(?:先)?(?:问我|问一下我|征得我的(?:同意|许可)|经过我的同意))')
_EN_ASK_BEFORE_NONWRITE=(
    r'(?:(?:please\s+)?(?:ask\s+me(?:\s+first)?|get\s+my\s+(?:approval|permission))\s+'
    rf'before\s+(?:you\s+)?(?:booking(?:\s+{_EN_OTHER_NP})?|buying\s+tickets?|checking\s+in|visiting\s+(?:the\s+)?museum|collecting\s+(?:the\s+)?order|paying|book\s+{_EN_OTHER_NP}|buy\s+tickets?|check\s+in|visit\s+(?:the\s+)?museum|collect\s+(?:the\s+)?order|pay)'
    rf'|before\s+(?:booking(?:\s+{_EN_OTHER_NP})?|buying\s+tickets?|checking\s+in|paying),?\s*(?:ask\s+me(?:\s+first)?|get\s+my\s+(?:approval|permission))'
    rf'|(?:please\s+)?wait\s+(?:until|for)\s+(?:(?:my|the)\s+)?(?:{_EN_OTHER_NP}\s+(?:is\s+(?:confirmed|approved)|confirmation)|payment\s+confirmation|me\s+to\s+confirm\s+{_EN_OTHER_NP}|my\s+confirmation|i\s+approve)\s+'
    rf'before\s+(?:(?:i|we)\s+)?(?:checking\s+in|check\s+in|booking(?:\s+{_EN_OTHER_NP})?|buying\s+tickets?|visiting\s+(?:the\s+)?museum|paying))')

_NONWRITE_ACTION_CLAUSE=re.compile(
    rf'(?:(?:do\s+not|don\'t)\s+)?{_EN_NONWRITE_ACT}(?:\s+{_EN_COND})?'
    rf'|{_EN_ASK_BEFORE_NONWRITE}'
    rf'|{_EN_COND}(?:\s*,?\s*{_EN_NONWRITE_ACT})'
    rf'|{_ZH_ASK_BEFORE_NONWRITE}'
    rf'|{_ZH_COND}{_ZH_NONWRITE_ACT}'
    rf'|{_ZH_NONWRITE_ACT}',re.I)
_COND_ONLY_CLAUSE=re.compile(rf'(?:{_EN_COND}|{_ZH_COND})',re.I)
_NONWRITE_ACTION_ONLY=re.compile(rf'(?:{_EN_NONWRITE_ACT}|{_ZH_NONWRITE_ACT}|{_ZH_ASK_BEFORE_NONWRITE}|{_EN_ASK_BEFORE_NONWRITE})',re.I)
_ZH_COND_WITH_ACTION=re.compile(rf'{_ZH_COND}{_ZH_NONWRITE_ACT}',re.I)

_ASSENT_CLAUSE=re.compile(
    r'(?:and\s+)?(?:(?:i|we)(?:\'ve|\s+have)?\s+(?:already\s+|do\s+)?'
    r'(?:approv(?:e|ed)|agree(?:d)?|confirm(?:ed)?|consent(?:ed)?|authori[sz](?:e|ed))'
    r'(?:\s+(?:this|the|my|our)\s+(?:itinerary|plan|trip))?'
    r'|(?:this|the|my|our)\s+(?:itinerary|plan|trip)\s+'
    r'(?:(?:looks|sounds|seems)\s+(?:good|fine|great|right)|works\s+for\s+(?:me|us)|(?:is|has\s+been)\s+(?:approved|confirmed)))'
    r'|我(?:已经)?(?:确认|同意)(?:了)?',re.I)
_EXPLICIT_SAVED_ASSENT=re.compile(r'我(?:已经|已)(?:明确)?(?:同意|确认)保存')

_CLAUSE_SPLIT=re.compile(
    r'[,，:：—–]|\s+(?:but|however|then)\s+'
    r'|\s+(?=nor\s+(?:do|have|is|are)\b)'
    r'|但是|不过'
    r'|(?<=.)\s*(?=(?:并|并且)(?:请|直接|立即|把)|(?<!规划)(?<!安排)(?<!设计)(?<!做)(?:并|并且)保存(?:$|[^一-龥]|这份|这个|行程|一下|吧|到)|然后(?:请|直接|立即|把|保存(?:$|[^一-龥]|这份|这个|行程|一下|吧|到)))',re.I)
_AND_SPLIT=re.compile(r'(?<!\bplan)\s+and\s+',re.I)
_AND_CLAUSE_TRIGGER=re.compile(
    r'\b(?:save|store|i|we|this|the\s+(?:plan|itinerary)|my\s+(?:hotel|payment|visa|ticket)|no\s+subway|check|visit|book|buy|collect|apply|issue|pay)\b',re.I)
_EDGE_JOIN=re.compile(r'^(?:(?:and|but|however|then|so|also)\s+|(?:并|并且|然后|但是|不过|而且)\s*)+',re.I)
_TRAILING_JOIN=re.compile(r'\s+(?:and|then)$',re.I)
_TRAILING_AND=re.compile(r'\s+and$',re.I)
_EN_OTHER_TAIL_RE=re.compile(rf'{_EN_OTHER_NP}$',re.I)
_ZH_OTHER_TAIL_RE=re.compile(rf'{_ZH_OTHER_NP}$',re.I)
_EN_OTHER_NP_RE=re.compile(_EN_OTHER_NP,re.I)
_ZH_OTHER_NP_RE=re.compile(_ZH_OTHER_NP)
_EN_OTHER_ITEM_FULL=re.compile(rf'(?:(?:or|and|nor)\s+)?{_EN_OTHER_NP}(?:\s+yet)?',re.I)
_ZH_OTHER_ITEM_FULL=re.compile(rf'(?:[或和与及]\s*)?{_ZH_OTHER_NP}',re.I)
_EN_AFTER_MEAL=re.compile(r'after\s+(?:breakfast|lunch|dinner)',re.I)
_EN_AS_YET=re.compile(r'as\s+yet',re.I)
_EN_HAVE_NOT=re.compile(r'(?:i|we)\s+have\s+not',re.I)
_EN_HAVE_NOT_PART=re.compile(r'(?:confirmed|approved|authori[sz]ed)\s+'+_EN_OTHER_NP+r'(?:\s+yet)?',re.I)
_ZH_HAVE_NOT=re.compile(r'我(?:们)?(?:还没|还没有|尚未|暂未|不)')
_ZH_HAVE_NOT_PART=re.compile(r'(?:确认|同意|批准)'+_ZH_OTHER_NP)
_EN_WAIT_TAIL=re.compile(r'(?:for\s+my\s+confirmation|until\s+i\s+approve)\s+before\s+checking\s+in',re.I)
_EN_PLEASE_WAIT=re.compile(r'(?:please\s+)?wait',re.I)
_EN_CONSTRAINT_CUE=re.compile(r'\b(?:without|with\s+no)\b',re.I)
_ZH_SAME_SENT_COND_LEAD=re.compile(r'^(?:等|等到|只有)')
_ZH_SELF_APPROVAL_LEAD=re.compile(r'^我(?:明确)?(?:同意|确认|批准|授权)')
_ZH_CHAR_RE=re.compile(r'[\u4e00-\u9fff]')


def _collapse_cjk_spaces(text):
    return re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])','',' '.join(text.split()))


_ZH_BAD_TRIP_MOD=re.compile(
    r'暂时|临时|暂定|暂缓|备选|备用|替代|草稿|草案|草拟|试用|试行|测试|示例|样例|练习|模拟|虚构|假想|预演|演练|演示|'
    r'非正式|不正式|不确定|不完整|不成熟|拟定|暂估|预估|预计|'
    r'待确认|待审|待定|待批|待核实|待商议|待改|作废|废弃|过期|撤回|修改前|未确认|未批准|未经|未同意|未授权|未审核|未决定|未定|未核实|未定稿|未最终|'
    r'还没|没(?:有)?(?:批准|确认|同意|授权|审核|决定|定|核实|定稿|想好|过目|敲定)|尚未|暂未|'
    r'初步|假设|假如|旧(?:版|的|行程|计划|方案|攻略)|上次|以前|之前|昨天|后天|下周|下个月|'
    r'再说|条件|可能|未必|先不|别(?!忘)|不要(?!安排(?!的|(?=$|[，,。！？.!?\s])))|不用')
_EN_BAD_TRIP_DEST=re.compile(
    r'\b(?:to|in)\s+(?:unapproved|provisional|conditional|temporary|temp|draft|backup|test|testing|'
    r'sample|demo|example|mock|fake|old|pending|unconfirmed|optional|maybe|later|tomorrow|yesterday|'
    r'tentative|hypothetical|cancel(?:l)?ed|rejected|revoked|deferred|unknown|tbd|wip|placeholder|'
    r'invalid|disputed|unverified|unauthorized|unauthorised|nowhere|nothing|none)\b',re.I)


def _is_bare_save_clause(clause):
    if _EN_BARE_SAVE.fullmatch(clause) is not None:
        return _EN_BAD_TRIP_DEST.search(clause) is None
    if _ZH_BARE_SAVE.fullmatch(clause) is not None:
        return _ZH_BAD_TRIP_MOD.search(clause) is None
    return False


def _split_and_segment(seg):
    matches=list(_AND_SPLIT.finditer(seg))
    if not matches:
        return [seg]
    pieces=[]
    start=0
    for m in matches:
        pieces.append(seg[start:m.start()])
        start=m.end()
    pieces.append(seg[start:])
    # Single right-to-left pass: split at `and` iff any later piece in this comma-free
    # segment contains a clause-trigger word (strict O(n) replacement for unbounded lookahead).
    split_after=[False]*(len(pieces)-1)
    seen_trigger=False
    for i in range(len(pieces)-1,0,-1):
        if not seen_trigger and _AND_CLAUSE_TRIGGER.search(pieces[i]):
            seen_trigger=True
        split_after[i-1]=seen_trigger
    result=[]
    buf_start=0
    for i,do_split in enumerate(split_after):
        if do_split:
            result.append(seg[buf_start:matches[i].start()])
            buf_start=matches[i].end()
    result.append(seg[buf_start:])
    return result


def _split_top_clauses(sentence):
    # Split clauses while keeping coordinated other-matter noun lists intact
    # ("my flight, my room, or the ferry", "hotel and flight", "酒店、车票和航班")
    # and dropping only exact benign interjections inside their narrow grammatical frames.
    split_parts=[]
    for seg in _CLAUSE_SPLIT.split(sentence):
        if not seg:continue
        if 'and' in seg.lower():
            for sub in _split_and_segment(seg):
                stripped=sub.strip()
                if stripped:
                    split_parts.append(stripped)
        else:
            stripped=seg.strip()
            if stripped:
                split_parts.append(stripped)
    raw=[]
    raw_had_and=[]
    n_split=len(split_parts)
    for idx,part in enumerate(split_parts):
        if idx+1<n_split:
            had_and=_TRAILING_AND.search(part) is not None
            raw.append(_TRAILING_JOIN.sub('',part))
            raw_had_and.append(had_and)
        else:
            raw.append(part)
            raw_had_and.append(False)
    merged_parts=[]
    prev_tail_en_other=False
    prev_tail_zh_other=False
    prev_has_write=False
    prev_last_part=''
    prev_had_and=False
    for idx,part in enumerate(raw):
        if not part:continue
        if merged_parts and idx+1<len(raw):
            nxt=raw[idx+1]
            if (_EN_AFTER_MEAL.fullmatch(part)
                    and prev_had_and and not prev_has_write
                    and len(merged_parts[-1])==1
                    and _PLAN_CLAUSE.fullmatch(prev_last_part)
                    and _EN_CONSTRAINT_CUE.search(prev_last_part) is not None
                    and _is_bare_save_clause(_EDGE_JOIN.sub('',nxt).strip())):
                prev_had_and=False
                continue
            if (_EN_AS_YET.fullmatch(part)
                    and len(merged_parts[-1])==1
                    and _EN_HAVE_NOT.fullmatch(prev_last_part)
                    and _EN_HAVE_NOT_PART.fullmatch(nxt)):
                prev_had_and=False
                continue
            if (part.lower()=='more importantly'
                    and prev_tail_en_other and not prev_has_write):
                prev_had_and=False
                continue
            if (part=='坦白说'
                    and len(merged_parts[-1])==1
                    and _ZH_HAVE_NOT.fullmatch(prev_last_part)
                    and _ZH_HAVE_NOT_PART.fullmatch(nxt)):
                prev_had_and=False
                continue
        if (merged_parts and part.lower()=='please'
                and len(merged_parts[-1])==1 and prev_last_part.lower()=='wait'):
            prev_had_and=False
            continue
        if (merged_parts and prev_tail_en_other and not prev_has_write
                and _EN_OTHER_ITEM_FULL.fullmatch(part)):
            merged_parts[-1].extend((', ',part))
            prev_tail_en_other=not part.lower().endswith('yet')
            prev_tail_zh_other=False
            prev_has_write=_has_write_trigger(part)
            prev_last_part=part
            prev_had_and=raw_had_and[idx]
            continue
        if (merged_parts and prev_tail_zh_other and not prev_has_write
                and _ZH_OTHER_ITEM_FULL.fullmatch(part)):
            merged_parts[-1].extend(('、',part))
            prev_tail_en_other=False
            prev_tail_zh_other=True
            prev_has_write=_has_write_trigger(part)
            prev_last_part=part
            prev_had_and=raw_had_and[idx]
            continue
        if (merged_parts and len(merged_parts[-1])==1
                and _EN_HAVE_NOT.fullmatch(prev_last_part)
                and _EN_HAVE_NOT_PART.fullmatch(part)):
            merged_parts[-1].extend((' ',part))
            prev_tail_en_other=_EN_OTHER_TAIL_RE.search(part) is not None
            prev_tail_zh_other=False
            prev_has_write=prev_has_write or _has_write_trigger(part)
            prev_last_part=part
            prev_had_and=raw_had_and[idx]
            continue
        if (merged_parts and len(merged_parts[-1])==1
                and _ZH_HAVE_NOT.fullmatch(prev_last_part)
                and _ZH_HAVE_NOT_PART.fullmatch(part)):
            merged_parts[-1].append(part)
            prev_tail_en_other=False
            prev_tail_zh_other=_ZH_OTHER_TAIL_RE.search(part) is not None
            prev_has_write=prev_has_write or _has_write_trigger(part)
            prev_last_part=part
            prev_had_and=raw_had_and[idx]
            continue
        if (merged_parts and len(merged_parts[-1])==1
                and _EN_PLEASE_WAIT.fullmatch(prev_last_part)
                and _EN_WAIT_TAIL.fullmatch(part)):
            merged_parts[-1].extend((' ',part))
            prev_tail_en_other=False
            prev_tail_zh_other=False
            prev_has_write=prev_has_write or _has_write_trigger(part)
            prev_last_part=part
            prev_had_and=raw_had_and[idx]
            continue
        merged_parts.append([part])
        prev_tail_en_other=_EN_OTHER_TAIL_RE.search(part) is not None
        prev_tail_zh_other=_ZH_OTHER_TAIL_RE.search(part) is not None
        prev_has_write=_has_write_trigger(part)
        prev_last_part=part
        prev_had_and=raw_had_and[idx]
    return [''.join(chunks) for chunks in merged_parts]


def _classify_clause(clause,prev_kind):
    c=_collapse_cjk_spaces(clause).strip(' .!！。')
    if not c:return 'empty'
    if _is_bare_save_clause(c):return 'save'
    if _EXPLICIT_SAVED_ASSENT.fullmatch(c):return 'benign'
    stripped=_EDGE_JOIN.sub('',c).strip()
    if stripped!=c and _is_bare_save_clause(stripped):return 'save'
    if _WAIVER_CLAUSE.fullmatch(c) or _WAIVER_CLAUSE.fullmatch(stripped):return 'waiver'
    # Any non-save clause containing a write-like word fails closed.
    if _has_write_trigger(c):return None
    for candidate in (c,stripped):
        if _SIMPLE_BENIGN_CLAUSE.fullmatch(candidate):return 'benign'
        if (_PLAN_CLAUSE.fullmatch(candidate)
                and _ZH_BAD_TRIP_MOD.search(candidate) is None
                and _EN_BAD_TRIP_DEST.search(candidate) is None):return 'benign'
        if _CONSTRAINT_CLAUSE.fullmatch(candidate):return 'benign'
        if _OTHER_MATTER_CLAUSE.fullmatch(candidate):return 'other'
        if prev_kind=='other' and _OTHER_CONTINUATION.fullmatch(candidate):return 'other'
        if _ASSENT_CLAUSE.fullmatch(candidate):return 'benign'
        if _NONWRITE_ACTION_ONLY.fullmatch(candidate):return 'nonwrite_action'
        if _ZH_COND_WITH_ACTION.fullmatch(candidate):return 'nonwrite_action'
        if _NONWRITE_ACTION_CLAUSE.fullmatch(candidate):
            return 'nonwrite_action'
    if _COND_ONLY_CLAUSE.fullmatch(c) or _COND_ONLY_CLAUSE.fullmatch(stripped):
        return 'nonwrite_action' if prev_kind=='nonwrite_action' else 'pending_cond'
    return None


def _clauses_allowed(text,*,require_save):
    saw_save=False
    prev_kind='start'
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence=sentence.strip()
        if not sentence:continue
        parts=_split_top_clauses(sentence)
        if not parts:continue
        sentence_kinds=[]
        i=0
        while i<len(parts):
            part=parts[i]
            kind=_classify_clause(part,prev_kind)
            if kind=='pending_cond':
                # Same-sentence comma-attached condition after save defaults to HOLD unless it
                # names an explicit non-trip object (preserving #3390 lines 674/679).
                if 'save' in sentence_kinds:
                    collapsed=_collapse_cjk_spaces(part)
                    if _ZH_CHAR_RE.search(collapsed):
                        cond_head=collapsed.split('之后',1)[0].split('后',1)[0]
                        if _ZH_SAME_SENT_COND_LEAD.search(collapsed) or not _ZH_OTHER_NP_RE.search(cond_head):
                            return False
                    elif not _EN_OTHER_NP_RE.search(part):
                        return False
                # A condition clause is allowed only when paired with an explicit non-write action.
                if i+1<len(parts):
                    next_kind=_classify_clause(parts[i+1],'start')
                    if next_kind=='nonwrite_action':
                        sentence_kinds.extend(('nonwrite_action','nonwrite_action'))
                        prev_kind='nonwrite_action'
                        i+=2
                        continue
                    combined=part+', '+parts[i+1]
                    if (not _has_write_trigger(part) and not _has_write_trigger(parts[i+1])
                            and _NONWRITE_ACTION_CLAUSE.fullmatch(combined)):
                        sentence_kinds.extend(('nonwrite_action','nonwrite_action'))
                        prev_kind='nonwrite_action'
                        i+=2
                        continue
                return False
            if kind=='nonwrite_action' and 'save' in sentence_kinds:
                collapsed=_collapse_cjk_spaces(part)
                cond_head=collapsed.split('之后',1)[0].split('后',1)[0]
                if (_ZH_SAME_SENT_COND_LEAD.search(collapsed)
                        or (_ZH_SELF_APPROVAL_LEAD.search(collapsed) and not _ZH_OTHER_NP_RE.search(cond_head))):
                    return False
            if kind is None:
                # Allow paired non-write action joined across a single comma ("Only after I confirm my hotel, check in",
                # "订票之前，先问我").
                if i+1<len(parts) and not _has_write_trigger(part) and not _has_write_trigger(parts[i+1]):
                    combined=part+', '+parts[i+1]
                    if _NONWRITE_ACTION_CLAUSE.fullmatch(combined):
                        sentence_kinds.extend(('nonwrite_action','nonwrite_action'))
                        prev_kind='nonwrite_action'
                        i+=2
                        continue
                return False
            sentence_kinds.append(kind)
            if kind!='empty':prev_kind=kind
            i+=1
        if 'waiver' in sentence_kinds:
            # A waiver ("不用问我" / "no need to ask me") is allowed only when the rest of
            # its sentence is strictly a bare save command.
            non_waiver=[k for k in sentence_kinds if k not in ('waiver','empty')]
            if non_waiver!=['save']:return False
        if 'save' in sentence_kinds:saw_save=True
    return saw_save or not require_save


def _flush_open_dashes(stack):
    while stack and stack[-1][0] not in ('(','（'):
        stack.pop()


def _unwrap_asides(text):
    if text.count('(')!=text.count(')') or text.count('（')!=text.count('）'):
        return None
    out=[]
    stack=[]
    pos=0
    for match in _ASIDE_TOKEN.finditer(text):
        start,end=match.span()
        if start>pos:
            out.append(text[pos:start])
        tok=match[0]
        if tok in ('(','（'):
            stack.append((tok,len(out)))
            out.append(tok)
        elif tok in (')','）'):
            _flush_open_dashes(stack)
            expected='(' if tok==')' else '（'
            if not stack or stack[-1][0]!=expected:
                return None
            _,open_idx=stack.pop()
            body=''.join(out[open_idx+1:]).strip()
            if not body:
                return None
            if not (_BENIGN_ASIDE.fullmatch(body) or _clauses_allowed(body,require_save=False)):
                return None
            out[open_idx:]=[' ']
        elif tok in ('——','—','––','–'):
            if stack and stack[-1][0]==tok:
                _,open_idx=stack.pop()
                body=''.join(out[open_idx+1:]).strip()
                if not body:
                    return None
                if not (_BENIGN_ASIDE.fullmatch(body) or _clauses_allowed(body,require_save=False)):
                    return None
                out[open_idx:]=[' ']
            else:
                stack.append((tok,len(out)))
                out.append(tok)
        else:
            _flush_open_dashes(stack)
            out.append(tok)
        pos=end
    if pos<len(text):
        out.append(text[pos:])
    _flush_open_dashes(stack)
    if stack:
        return None
    return ''.join(out)


def _meta_prefix_in_slice(text,start,end,*,at_seg_start):
    pos=start
    if not at_seg_start:
        comma_en=text.find(',',pos,end)
        comma_zh=text.find('，',pos,end)
        if comma_en==-1 and comma_zh==-1:
            return False
        if comma_en==-1:
            pos=comma_zh+1
        elif comma_zh==-1:
            pos=comma_en+1
        else:
            pos=(comma_en if comma_en<comma_zh else comma_zh)+1
    while True:
        comma_en=text.find(',',pos,end)
        comma_zh=text.find('，',pos,end)
        if comma_en==-1:
            sep=comma_zh
        elif comma_zh==-1:
            sep=comma_en
        else:
            sep=comma_en if comma_en<comma_zh else comma_zh
        piece_end=end if sep==-1 else sep
        if _META_REQUEST.match(text[pos:piece_end]) is not None:
            return True
        if sep==-1:
            return False
        pos=sep+1


def _meta_suffix_at(text,start,seg_end):
    pos=start
    while pos<seg_end and text[pos] in ' ,，:：':
        pos+=1
    if pos>=seg_end or text[pos] in _QUOTE_CHARS:
        return False
    tail=text[pos:min(seg_end,pos+128)]
    return _META_REQUEST.match(tail) is not None or _META_SUFFIX.match(tail) is not None


_EN_META_VERB=r'(?:translate|rephrase|paraphrase|repeat|quote)'
_EN_META_LEAD=r'(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:help(?:\s+(?:me|us))?(?:\s+to)?\s+)?'
_EN_META_OBJ=r'(?:\s+(?:this|that|it|the\s+(?:phrase|sentence|word|quote)))?'
_EN_META_TARGET=r'(?:\s+(?:into|to|in)\s+(?:chinese|english|japanese|korean|french|spanish|german))?'
_EN_META_FOR=r'(?:\s+for\s+(?:me|us))?'
_ZH_META_VERB=r'(?:翻译|复述|改写|引用)'
_ZH_META_OBJ=r'(?:(?:下面)?(?:这(?:句|段)(?:话|内容)?|该句))?'
_ZH_META_TARGET=r'(?:成(?:中文|英文|英语|汉语|日语|韩语|法语|西班牙语|德语))?'
_PURE_META_FRAME=re.compile(
    r'for\s+example'
    rf'|{_EN_META_LEAD}{_EN_META_VERB}{_EN_META_OBJ}{_EN_META_TARGET}{_EN_META_FOR}'
    rf'|how\s+(?:do|would)\s+(?:you|i)\s+say{_EN_META_TARGET}'
    r'|例如|示例|举例'
    rf'|(?:(?:请|麻烦)(?:帮我|给我)?|帮我|给我)?(?:把|将)?{_ZH_META_OBJ}{_ZH_META_VERB}{_ZH_META_OBJ}{_ZH_META_TARGET}(?:一下)?'
    rf'|{_ZH_META_OBJ}(?:怎么|如何|怎样){_ZH_META_VERB}',re.I)
_PURE_META_QUESTION=re.compile(
    r'(?:can|could|would)\s+you\b|how\s+(?:do|would)\s+(?:you|i)\s+say\b|(?:怎么|如何|怎样)(?:翻译|复述|改写|引用)',re.I)


def _blank_spans(text,spans):
    parts=[]
    pos=0
    for start,end in spans:
        parts.append(text[pos:start])
        parts.append(' '*(end-start))
        pos=end
    parts.append(text[pos:])
    return ''.join(parts)


def _nonplanning_erase_spans(text):
    """Single-pass O(n) quote classification; returns None to fail closed unless each erased segment is a pure meta frame."""
    spans=_quoted_data_spans(text)
    if not spans:
        return (),()
    sensitive=[]
    for start,end in spans:
        span=text[start:end]
        has_sensitive=(_has_write_trigger(span)
                       or _DENIAL.search(text,start,end) is not None
                       or _APPROVAL.search(text,start,end) is not None
                       or _ASK_USER.search(text,start,end) is not None)
        if not _is_closed_quote_span(text,start,end):
            if has_sensitive or sensitive or _UNCLOSED_QUOTE_CUE.search(text,start,end) is not None:
                return None
            continue
        if has_sensitive:
            sensitive.append((start,end))
    if not sensitive:
        return (),()
    stripped=text.strip().rstrip('。.!！').strip()
    if any(text[start:end]==stripped for start,end in spans):
        return sensitive,()
    breaks=[]
    si=0
    n_spans=len(spans)
    for part in _SOURCE_BREAK.finditer(text):
        p_start=part.start()
        while si<n_spans and spans[si][1]<=p_start:
            si+=1
        if si<n_spans and spans[si][0]<=p_start<spans[si][1]:
            continue
        breaks.append((p_start,part.end()))
    erase=[]
    meta_segs=[]
    bi=0
    n_breaks=len(breaks)
    sp_i=0
    idx=0
    n_sens=len(sensitive)
    while idx<n_sens:
        left,_=sensitive[idx]
        while bi<n_breaks and breaks[bi][1]<=left:
            bi+=1
        seg_start=breaks[bi-1][1] if bi>0 else 0
        seg_end=breaks[bi][0] if bi<n_breaks else len(text)
        group_end=idx+1
        while group_end<n_sens and sensitive[group_end][1]<=seg_end:
            group_end+=1
        while sp_i<n_spans and spans[sp_i][1]<=seg_start:
            sp_i+=1
        seg_pos=seg_start
        seen_meta=False
        seg_erase_start=len(erase)
        for j in range(idx,group_end):
            s_left,s_right=sensitive[j]
            while sp_i<n_spans and spans[sp_i][0]<s_left:
                g_end=spans[sp_i][0]
                if not seen_meta and g_end>seg_pos:
                    if _meta_prefix_in_slice(text,seg_pos,g_end,at_seg_start=seg_pos==seg_start):
                        seen_meta=True
                seg_pos=spans[sp_i][1]
                sp_i+=1
            if not seen_meta and s_left>seg_pos:
                if _meta_prefix_in_slice(text,seg_pos,s_left,at_seg_start=seg_pos==seg_start):
                    seen_meta=True
            seg_pos=s_right
            if seen_meta or _meta_suffix_at(text,s_right,seg_end):
                erase.append((s_left,s_right))
        if len(erase)>seg_erase_start:
            rem_parts=[]
            rem_pos=seg_start
            for e_left,e_right in erase[seg_erase_start:]:
                rem_parts.append(text[rem_pos:e_left])
                rem_parts.append(' '*(e_right-e_left))
                rem_pos=e_right
            rem_parts.append(text[rem_pos:seg_end])
            norm_rem=_collapse_cjk_spaces(''.join(rem_parts)).strip(' ,，:：')
            if _PURE_META_FRAME.fullmatch(norm_rem) is None:
                return None
            strip_end=seg_end
            if (strip_end<len(text) and text[strip_end] in '?？'
                    and _PURE_META_QUESTION.search(norm_rem) is not None):
                strip_end+=1
            meta_segs.append((seg_start,strip_end))
        idx=group_end
    return erase,meta_segs


def _trip_write_refused(text):
    if not _has_write_trigger(text):return False
    # Omit verified closed quoted examples inside pure meta frames, keeping identical instructions
    # outside the quote. Any unclosed sensitive quote or non-allowlisted segment text fails closed.
    result=_nonplanning_erase_spans(text)
    if result is None:return True
    erase,meta_segs=result
    if erase:
        text=_blank_spans(text,erase)
    text=NONPERSISTENT_SAVE.sub(lambda m:' '*len(m[0]),text)
    masked=_mask_non_command_write(text)
    if not _has_write_trigger(masked):
        if not erase:
            return False
        stripped_meta=_blank_spans(masked,meta_segs) if meta_segs else masked
        unwrapped=_unwrap_asides(stripped_meta)
        if unwrapped is None:return True
        if '?' in unwrapped or '？' in unwrapped:return True
        return not _clauses_allowed(unwrapped,require_save=False)
    # Structural default-HOLD: any question mark or unapproved aside/clause refuses the write.
    unwrapped=_unwrap_asides(masked)
    if unwrapped is None:return True
    if '?' in unwrapped or '？' in unwrapped:return True
    return not _clauses_allowed(unwrapped,require_save=True)


def publication_held(text,*,preview=False):
    normalized=unicodedata.normalize('NFKC',text).replace('’',"'")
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
            if not answer_only and previous is not None and previous.get('authority','none')!='none':
                anchors.update(previous.get('authority_source_message_ids') or ())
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
            ro_start=(city['source_index'] if previous is not None and not self._same_prior_city(read_only,previous)
                      and (previous.get('city') is not None or previous.get('facts',{}).get('city') is not None) else 0)
            ro_hints=[]
            if previous is not None and self._same_prior_city(read_only,previous):
                old_city=previous.get('city')
                if old_city is not None and old_city.get('status')=='resolved' and len(old_city.get('candidates',[]))==1:
                    c=old_city['candidates'][0]
                    ro_hints.extend(h for h in (c.get('name'),c.get('parent_city'),c.get('province')) if h)
            ro_hints.extend(h for h in (city.get('normalized_name'),city.get('province')) if h)
            return self._discuss(worker,binding,state,original.locale,turns,refs,
                day_count=read_only.duration_days,planning_window=window,destination=city['query'],
                target_hints=tuple(dict.fromkeys(ro_hints)),history_start_index=ro_start)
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
        city_switched=False
        if prior_city is not None:
            same_target=any(candidate['adcode']==city.adcode or
                candidate['level']=='province' and candidate['name']==city.province
                for candidate in prior_city['candidates'])
            city_switched=not same_target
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
        target_hints=tuple(h for h in (city.name,city.parent_city,city.province) if h)
        discuss_start=date_boundary if city_switched else 0
        if undated and calendar is None:
            state=context(worker,binding,state,dict(authority=authority,status='plan_preview',city=resolution))
            return self._discuss(worker,binding,state,original.locale,turns,refs,day_count=intake.duration_days,
                           destination=intake.city['query'],target_hints=target_hints,history_start_index=discuss_start)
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
                           planning_window=window,introduction=introduction,
                           constraint_destination=intake.city['query'],target_hints=target_hints,
                           history_start_index=discuss_start)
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
