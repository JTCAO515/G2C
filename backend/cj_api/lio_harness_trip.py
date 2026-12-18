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
from .lio_harness.data import ToolResult, TripFile, WriteStatus, write_action
from .lio_harness.history import _AUXILIARIES
from .lio_harness.ports import perform
from .lio_harness.switch import safety_profile_enabled, trip_edit_enabled, trip_ensure_enabled, trip_read_enabled
from .lio_harness.trip_edit import ACCEPTED, EDIT_TARGET, NOT_SAVED, PROPOSED, UNAVAILABLE, UNKNOWN
from .lio_planning_grounding import EARLIER_DURATION, NEGATED, NUMBER, OPEN_PLAN, PLAN_REQUEST, planning_withdrawn
from .lio_positive_trip import known_city_term, known_destination, supports

_audit = logging.getLogger('cj_usage.audit')
# Eligible rows only. The host also needs evidence in this turn before it can call first_journey.
TRAVEL_ROWS = frozenset({'entry_policy', 'trip_plan', 'city_transport', 'payment', 'food', 'weather', 'general'})

# The planner already recognises save refusals and withdrawals. A journey also has a write
# before any plan exists: creating the container or touching the active one.
_READ_ONLY = re.compile(
    r'只读|仅供(?:参考|讨论|咨询)|(?:只|仅)(?:是)?(?:想|要|做|给|提供)?(?:咨询|询问|了解|回答|问问|问一下|聊聊|讨论|建议|参考|预览|查看|看看(?=$|[。！？，, ]))|'
    r'\boff the record\b|'
    r'\bread[\s\u2010-\u2014-]+only\b|\b(?:advice|information|suggestions?|preview|discussion) only\b|'
    r'\b(?:only|just) (?:want (?:to )?|need |give me |for )?(?:advice|information|suggestions?|discuss|chat|talk|browsing|asking|ask|answer)\b')

_TRIP_NOUN = r'(?:journeys?|trips?|itinerar(?:y|ies)|(?:travel|trip) plans?)'
_DATA_EN = r'(?:changes|records?|history|activity|timestamps?|last[_ ](?:active(?:_at)?|seen)|anything|information|data)'

# Refusing permission is sufficient even when the action is implicit ("I don't consent
# to a new trip"). Do not require the traveler to name a storage operation as well.
_NO_PERMISSION = re.compile(
    r'(?:未经?|没有|没|不|拒绝|撤销|撤回)(?:曾|会|再|予以|给予|给你|获得|得到)?(?:(?:我们?的)?(?:授权|许可|批准|同意)|我们?的允许)|'
    r'(?:未|没有|没|不)(?:给|赋予|授予)[^，,。！？.!?；;]{0,24}(?:权限|许可|授权)|'
    r"\b(?:not|don't|didn't|haven't|won't|never|without|refuse(?: to)?|decline|withdraw|revoke|yet to|no) "
    r'(?:(?:give|given|grant|granted|giving|granting) (?:(?:you|the app|lio) )?)?(?:(?:my|our|your|any) )?'
    r'(?:yet )?(?:consent(?:ed|ing)?|authori[sz](?:e|ed|ing|ation)|permission|approval|approved?|agreed?|'
    rf'(?:permit|allow)\b[^.!?;]{{0,48}}\b(?:{_TRIP_NOUN}|one|creating|opening|saving|recording|updating|refreshing))\b')

# Keep the broad refusal boundary. Possessives, dates,
# destinations and other modifiers do not grant permission to touch a trip.
_TRIP_ZH = r'(?:出行|行程|旅程|旅行|旅游计划)'
_DATA_ZH = rf'(?:时间|记录|信息|资料|数据|内容|偏好|{_TRIP_ZH}|对话|消息|历史)'
_PERSIST_ZH = r'创[建立]|新建|建立|新增|新开|生成|添加|更新|修改|更改|写入|刷新|留存|存储|储存|存下|持久化|记住|记录|记下|删除'
_CHANGE_ZH = r'调整|重写|覆盖|替换|放进|加入|增加|(?:算|当|视)(?:成|作|为)'
_JOURNEY_ACTION_ZH = rf'建|动|改|碰|开|规划|安排|{_CHANGE_ZH}'
_NO_WRITE_ZH = re.compile(
    rf'{_TRIP_ZH}(?:保持不变|[^。！？；]{{0,24}}(?:不要|别|勿|不允许)(?:再|做|作)?(?:任何)?(?:动|改|碰|调整|变更))|'
    r'(?:(?:别|勿|无需|拒绝|禁止|不(?:能|可|要|必|用|许|想|做|作|再|准|得|允许|同意|需要|希望|进行))[^，,。！？.!?；;]{0,20}|不)'
    rf'(?:{_PERSIST_ZH}|'
    r'(?:存|记)(?:任何|这些?|我的)|'
    rf'{_TRIP_ZH}[^，,。！？.!?；;]{{0,24}}(?:调整|改动|变更|变动)|'
    rf'(?:存|记|改动|变更)(?:$|[，,。！？.!?；;]|[^，,。！？.!?；;]{{0,24}}{_DATA_ZH})|'
    rf'(?:{_JOURNEY_ACTION_ZH})[^，,。！？.!?；;]{{0,24}}{_TRIP_ZH})')

_PERSIST_EN = r'(?:creat|delet|writ)(?:e|ing)|(?:record|track|remember|register)(?:ing)?|log(?:ging)?'
_JOURNEY_ACTION = (
    r'(?:open|start|build|add|refresh|touch|edit|mark|keep|bump|alter|adjust|affect|append)(?:ing)?|'
    r'(?:initiat|updat|chang|mak|revis|overwrit|rewrit|replac|arrang)(?:e|ing)|'
    r'modify(?:ing)?|put(?:ting)?|treat|count|consider')
_NEGATIVE_EN = r"\b(?:do not|don't|never|without|avoid|refrain from|no need to|not asking you to|not to|not|no)\b"
_NO_WRITE_EN = re.compile(
    rf'\bno (?:new )?(?:{_TRIP_NOUN}|changes|updates|records?|edits?|writes?)\b(?! of\b)|'
    rf'\b{_TRIP_NOUN} (?:must|should|may|can) not be (?:created|opened|modified|changed|updated|edited)\b|'
    rf'\b(?:leave|keep)\b[^.!?;]{{0,48}}\b{_TRIP_NOUN} (?:alone|untouched|unchanged|as is|as it is)\b|'
    rf'{_NEGATIVE_EN}(?:,[^,.!?;]{{1,64}},)?\s+'
    r'(?:(?:automatically|ever|please|consent to|(?:want|allow) (?:(?:you|the app|lio) )?to)\s+)*'
    rf'(?:{_PERSIST_EN}|'
    r'(?:add|put|adding|putting) (?:this|it|that|anything|these)\b|'
    r'(?:update|refresh|change|modify|touch|edit)(?=$|[.,!?;]| (?:it|this)\b)|'
    rf'(?:{_JOURNEY_ACTION}|plan(?:ning)?|want)\b[^.!?;]{{0,64}}\b(?:{_TRIP_NOUN}|{_DATA_EN}|plans?|this|one))\b')

# A request for the traveler's decision can stand on its own. A factual
# confirmation ("my hotel isn't confirmed") cannot withhold a different action.
_APPROVAL = r'(?:confirmation|agreement|permission|consent|approval|authori[sz]ation)'
_APPROVAL_ZH = r'(?:确认|同意|批准|许可|授权|允许)'
# A direction to wait for the traveler is sufficient even when the operation
# was named in another sentence. A bare confirmation must end there or lead
# into a sequencing instruction; a following factual object belongs to it.
_OWNER_DECISION = rf'(?:(?:confirm|consent)(?:ed)?|approved?|agreed?|authori[sz]ed?|say|give (?:you )?(?:my|our|the|{_APPROVAL}))'
_DECISION_MODIFIERS = (rf"(?:(?:{'|'.join(_AUXILIARIES)}|be|been|able to|ready to|a chance to|time to|get to|to|"
                       r"first|now|still|just|[a-z]+ly) ){0,5}")
_WAIT_DECISION = re.compile(
    r"\b(?:(?:wait|hold(?: off)?|pause|not) (?:until|till) (?:i|we)(?:'m|'re|'ve|'ll)? |"
    r"wait for (?:me|us) to |(?P<need>(?:i|we) (?:need to|have to|must) ))"
    rf"{_DECISION_MODIFIERS}(?P<decision>{_OWNER_DECISION})\b")
_OWNER_DECISION_ZH = rf'(?:{_APPROVAL_ZH}|点头|说(?:可以|好|行))'
_WAIT_FOR_OWNER = re.compile(
    rf'\b(?:wait|hold(?: off)?|pause|not) (?:until|till) you (?:have|get|receive) (?:my|our) {_APPROVAL}\b|'
    rf'\b(?:until|after|only (?:if|when|once)) (?:i|we) {_DECISION_MODIFIERS}{_OWNER_DECISION}(?=$|,)|'
    rf'(?:前(?:请|要|须)?先?|先)(?:和|与|跟|向)我们?{_APPROVAL_ZH}(?:一下)?(?=$|[，,]|再|[之以]?后)|'
    rf'(?:在|经|等到?|待|由|要|必须)我们?先?{_OWNER_DECISION_ZH}了?(?:[之以]?[前后]|再|才|$|[，,])|'
    rf'(?:^|[，,])我们?(?:需要|得|必须)?先?{_OWNER_DECISION_ZH}了?[之以]?后(?:再|才)|'
    rf'(?:^|[，,])我们?(?:需要|得|必须)?先{_APPROVAL_ZH}(?:一下)?$|'
    rf'有我们?的{_APPROVAL_ZH}才')
_OWNER_CHECK = re.compile(
    rf'\b(?:(?:ask|check with) (?:me|us) (?:first|before|for)|ask first|before [^.!?;]{{1,48}}\bask (?:me|us)$|'
    rf'(?:ask for|wait for|get|obtain|need|requires?) (?:my |our )?(?:explicit )?{_APPROVAL}|'
    rf'only with (?:my|our) {_APPROVAL}|(?:my|our) {_APPROVAL} is (?:required|pending)|'
    r'(?:i|we) (?:need to|must) (?:agree|approve))\b|'
    r'^(?:please )?wait for (?:my|our) [\w-]+(?: [\w-]+)?$|^请?等我(?!的)[^，,]{1,12}$|'
    rf'(?:先(?:让|询问|问过?)|前问)我|(?:征得|征求|经过|取得|得到|须经)(?:本人|我们?的?)?{_APPROVAL_ZH}')
_UNCONFIRMED = re.compile(
    r"\b(?:i|we) (?:(?:haven't|have not|have never) (?:yet )?confirmed|(?:need to|must|have yet to) confirm)(?: yet)?"
    rf"(?:$| (?:(?!(?:for|on|in|during|before|after)\b)[\w'-]+ ){{0,5}}{_TRIP_NOUN}\b)|"
    rf"\b{_TRIP_NOUN} (?:has|have) not been confirmed by (?:me|us)\b|"
    rf'(?:^|[，,])(?:我们?)?(?:还|尚)?(?:没有|没|未)确认(?:$|[^，,。！？]{{0,16}}{_TRIP_ZH})')

# Bind the write to a record in the same clause. "Open" and 开 alone can
# describe a venue. Time/activity words alone do not identify a trip either.
_WRITE_ACTION = re.compile(rf'\b(?:{_JOURNEY_ACTION}|{_PERSIST_EN}|plan(?:ning)?)\b|{_PERSIST_ZH}|{_JOURNEY_ACTION_ZH}')
_WRITE_OBJECT = re.compile(rf'\b(?:{_TRIP_NOUN}|{_DATA_EN}|this|it|one)\b|{_DATA_ZH}')
_NEGATIVE = re.compile(rf'{_NEGATIVE_EN}|不要|别|勿|不许|禁止|无需|不用')
_RECORD_ACTION = re.compile(
    rf"\b(?:{_JOURNEY_ACTION}|{_PERSIST_EN}|only plan) (?:(?!(?:before|after|if|when|until|for|on|during)\b)[\w'-]+ ){{0,8}}?"
    rf'\b(?:{_TRIP_NOUN}|{_DATA_EN}|it|one)\b(?: time)?|'
    rf'\b(?:this|the|a) {_TRIP_NOUN} (?:is|can be) (?:created|updated|changed)\b|\bdo (?:it|that)\b|'
    rf'(?:{_PERSIST_ZH}|{_CHANGE_ZH}|开[启始]|[建开动改碰算](?=(?:一[个趟]|新|这|我|{_TRIP_ZH})))'
    rf'[^，,。！？；]{{0,24}}?(?:{_TRIP_ZH}(?:计划|的活动时间)?|活动时间|活跃时间)|'
    r'新建(?=$|[，,。！？；])')

# The sequencing binds the operation to a future decision. What the traveler
# will say or do to grant it is intentionally opaque.
_BEFORE_ACTION = re.compile(
    r"\b(?:do not|don't|never)\b[^,.!?;]{0,64}$|"
    r'\b(?:ask|check|confirm) (?:whether|if) (?:you (?:may|can|should) |to )?$|'
    r'(?:确认|询问|问我)(?:一下)?(?:是否|能否|可否)(?:可以|允许|能)?$|'
    r'\b(?:before|prior to|when) (?:you (?:\w+ ){0,2}|to )?$|\bwait for\b[^.!?;]{0,64}$|'
    r'\b(?:if|when|once|after|until|unless|only with) (?:i|we|my|our)\b[^.!?;]{0,64}$|'
    r'(?:(?:先问|我|只有|如果|先确认|同意)[^。！？；]{0,48}(?:才|再|后)|(?:如果|只有|等我)[^。！？；]{0,48}[，,])'
    r'(?:能|可以|可)?(?:为我|给我|帮我)?\s*$')
# For planning alone, require the traveler's own decision to govern the
# sequence. Confirming another fact before planning leaves that fact separate.
_OWNER_THEN_PLAN = re.compile(
    rf'(?:^|[，,]|等|待|只有|如果)我们?(?:先)?{_APPROVAL_ZH}了?(?:[之以]?后)?[，,]?(?:才|再)(?:能|可以)?(?:规划|安排)')
_AFTER_ACTION = re.compile(
    r'(?: (?:to|for|in|from) [^,.!?;]{1,48}?)?\s*[,，]?\s*'
    rf'(?:only )?(?:if|when|after|once|until|unless|subject to|with my {_APPROVAL})\b|'
    r'(?:之|以)?前|(?:必须|需要?|要)(?:我|先|等|经|征|得到)')


def _holds_write(sentence):
    if _OWNER_CHECK.search(sentence) or _UNCONFIRMED.search(sentence) or _OWNER_THEN_PLAN.search(sentence):
        return True
    for action in _RECORD_ACTION.finditer(sentence):
        before, after = sentence[:action.start()], sentence[action.end():]
        if _BEFORE_ACTION.search(before) or _AFTER_ACTION.match(after):
            return True
        if before.endswith('only ') and after.startswith((' with my ', ' with our ')):
            return True
    return False


# Exclude only whole clauses with a known non-write reading. Present perfect
# describes past saves; "don't save", "I don't want" and withheld permission
# never qualify. Facts and preferences alone cannot supply travel evidence.
_STATE = r'(?:saved|booked|reserved|planned|scheduled)'
_EMPTY_SUBJECT = (r"(?:(?:i|we) (?:still |currently )?(?:have no |(?:don't|do not) have (?:any |an? )?)|"
                  r"there (?:is|are) no )")
_PAST_SAVE = (r"(?:i|we)(?:(?: still)? (?:have not|haven't|have never)|'ve never|'ve not) (?:yet )?saved "
              rf"(?:(?:any |an? |my |our )?{_TRIP_NOUN}|anything)")
_ZH_EMPTY = r'(?:还)?(?:没有|没|未)'
_ZH_PLAN = rf'{_TRIP_ZH}(?:计划)?'
_EMPTY_STATE = re.compile(
    rf'(?:{_EMPTY_SUBJECT}(?:(?:(?:{_STATE}|existing|upcoming) )?{_TRIP_NOUN}(?: {_STATE}| reservations)?|plans? to cancel)|'
    rf'{_PAST_SAVE}|no {_TRIP_NOUN} (?:{_STATE}|yet))'
    r"(?: on (?:my|our) calendar| in the app| for (?:this|next) (?:week|month|year)| (?:to|for|in) (?P<place>[\w']+))?"
    r'(?: yet| before| so far)?|'
    rf'(?:我们?)?(?:目前|现在|之前|暂时|从来|一直)?(?:{_ZH_EMPTY}(?:任何)?(?:已)?保?存(?:过|好|的|任何|一[个份趟次])*{_ZH_PLAN}|'
    rf'{_ZH_PLAN}{_ZH_EMPTY}保?存)(?:呢)?')

# Separate the action's direct object from a trip used as context. Changing
# hotels on a trip is a preference; changing a trip that includes hotels is a write.
_PACE = r'(?:rushed|tight|packed|busy|hectic|expensive|tiring|long)'
_LOAD_ZH = r'(?:走路|步行|爬楼|赶路)'
_PACE_ZH = r'(?:太|很|过|非常)?(?:早|晚|累|紧凑|紧|满|赶|远|多)'
_TOPIC_ZH = (rf'(?:(?:太多|很多)?(?:购物类?|{_LOAD_ZH})|{_LOAD_ZH}太多|(?:需要)?走(?:太|很)多路|商业|夜间|早上|(?:需要)?早起|'
             rf'一大早|赶时间|{_PACE_ZH})')
_CONTENT_ZH = re.compile(
    r'(?:请)?(?:我们?)?(?:别|不要|不想|不用)(?:(?:给|帮)我|在行程里)?'
    rf'(?:(?:规划|安排)(?:任何)?{_TOPIC_ZH}的?(?:出行|行程|旅行|点)?|'
    rf'(?:把|将){_TRIP_ZH}(?:规划|安排|排)得?{_PACE_ZH}|'
    r'(?:修改|更改|调整|改变)(?:我的|我们的|原来的)?(?:酒店|预算|节奏)|添加购物点|把购物添加到行程里)')
_PREFERENCE = re.compile(r"(?:please )?(?:i |we )?(?:don't|do not) (?:want to )?(?P<verb>\w+) (?P<object>.+)")
_TRIP_CONTEXT = re.compile(rf' (?:on|during|for) (?:my|our|this|the) {_TRIP_NOUN}$')
_TRAVEL_PARTY = r'(?: for (?:me|us|(?:my|our|the) (?:parents|kids|children|family|group)))?'
_CONTENT_OBJECT = {
    'plan': rf'(?:a |any )?(?:shopping|early morning|{_PACE}) {_TRIP_NOUN}|(?:too much|excessive) walking',
    'add': rf'(?:any )?shopping(?: stops)?(?: to (?:my|this|the) {_TRIP_NOUN})?',
    'make': rf'(?:it|(?:my|our|this|the) {_TRIP_NOUN}) too {_PACE}{_TRAVEL_PARTY}',
    'change': r'(?:my |our |the )?(?:hotels?|trains?|budget|pace)',
    'start': r'(?:too )?(?:early|late)',
}


def _content_constraint(clause):
    if _CONTENT_ZH.fullmatch(clause) or re.fullmatch(r'no trips? to (?:the )?shopping mall(?: please)?', clause):
        return True
    preference = _PREFERENCE.fullmatch(clause)
    if not preference:
        return False
    verb, target = preference.groups()
    direct = _TRIP_CONTEXT.sub('', target)
    # "want to" introduces the actual verb. A budget or pace verb may still
    # introduce a second action, as in "don't rush updating my itinerary".
    if verb in ('spend', 'exceed', 'walk', 'rush'):
        if verb == 'rush' and re.fullmatch(rf'(?:through )?(?:my|our|this|the) {_TRIP_NOUN}', direct):
            return True
        return not (_WRITE_OBJECT.search(direct) or _WRITE_ACTION.search(target) or _OWNER_CHECK.search(target)
                    or _NEGATIVE.search(target) or planning_withdrawn(target))
    action = {'want': 'plan', 'adjust': 'change', 'modify': 'change'}.get(verb, verb)
    pattern = _CONTENT_OBJECT.get(action)
    return pattern is not None and re.fullmatch(pattern, direct) is not None


def _exclude_fact_or_preference(match):
    clause = re.sub(r'^(?:but |and |但是?|而且)', '', match[0].strip())
    fact = _EMPTY_STATE.fullmatch(clause)
    if fact and (not fact['place'] or fact['place'] == 'china' or known_city_term(fact['place'])):
        return ''
    # Keep a shared negation attached to both verbs unless the next action
    # has its own subject. Every part must be a preference to exclude it.
    parts = re.split(r' (?:and|but) (?=(?:i|we) )', clause)
    return '' if all(_content_constraint(part) for part in parts) else match[0]


_CONFIRMATION_PART = re.compile(
    r'(?:[,，]\s*)?(?:\b(?:and(?: then)?|or|as well as|then|but)\b|[&/])|[,，]|'
    r'\b(?:before|after)\b(?=[^,]*\bconfirm(?:ed)?\b)')
_EVENT_TIME = re.compile(
    r"\b(?!(?:the|my|our|this|that|new|travel)\b)[a-z][a-z'-]* (?:dates?|schedules?|times?)\b|"
    r'\b(?:dates?|schedules?|times?) (?:of|for) (?:the |an? )[\w-]+\b')


def _confirming_fact(part):
    from cj_message.lio_followups import chip_topics
    from .lio_planning_consult import _FACT_TOPIC, _TRANSIT

    # A second decision can have its own subject or share the first one.
    if _RECORD_ACTION.search(part) or re.search(rf'\b(?!confirm(?:ed)?\b){_OWNER_DECISION}\b', part):
        return False
    # "Before buying tickets" describes timing, not the object of "confirm".
    target = re.split(r'\b(?:before|after)\b', part, maxsplit=1)[0].strip()
    target = _TRIP_CONTEXT.sub('', target)
    if not target or re.search(rf'\b(?:{_TRIP_NOUN}|plans?|{_APPROVAL}|{_DATA_EN})\b', target):
        return False
    if re.search(r'\bopen(?:ing)? (?:this|that|it|one)\b', target):
        return False
    return bool(_FACT_TOPIC.search(target) or _TRANSIT.search(target) or _EVENT_TIME.search(target)
                or 'stay' in chip_topics(target)
                or re.match(r'(?:first )?(?:whether|if) there (?:is|are)\b', target))


def _waits_for_decision(sentence):
    for wait in _WAIT_DECISION.finditer(sentence):
        tail = sentence[wait.end():].strip()
        if wait['need'] and 'first' not in wait[0].split() and not re.match(r'(?:first|before)\b', tail):
            continue
        # An unrelated fact cannot release a wait on another object or verb.
        if wait['decision'] in ('confirm', 'confirmed') and all(
                _confirming_fact(part) for part in _CONFIRMATION_PART.split(tail)):
            continue
        return True
    return False


# Paraphrases of "wait for my approval" do not converge on a pattern, and the two errors are not equal: holding a
# journey back only defers it to a later turn or the first save, while creating one overrides the traveler. So one
# sentence that both speaks of a traveler's decision and names a journey (or creating one) holds the write. Facts
# confirmed without a journey in the same sentence ("confirm my hotel", "确认展览日期") are left to the rules below.
_DECISION_EN = re.compile(
    r'\b(?:approv(?:e[sd]?|al|ing)|confirm(?:s|ed|ing|ation)?|consent(?:s|ed|ing)?|authori[sz](?:e[sd]?|ing|ation)|'
    r'permi(?:t|ts|tted|ssion)|agree(?:s|d|ing|ment)?|sign(?:s|ed)? off|go-ahead|green light)\b')
_DECISION_ZH = re.compile(r'确认|同意|批准|授权|允许|许可|点头')
_JOURNEY_EN = re.compile(rf'\b(?:{_TRIP_NOUN}|creat(?:e[sd]?|ing|ion)|open(?:ing)? (?:a|one|the|it|new))\b')
_JOURNEY_ZH = re.compile(r'出行|行程|旅程|新建|创建|建立|开启|再[建开]|[建开](?:一|新)?[个趟份]')


# Two narrow readings are not a wait. A trip named only as the time or setting of a fact ("my hotel for this trip",
# "确认开放时间再安排行程"), and a decision the traveler states as already given, with no condition or negation in it.
_JOURNEY_SETTING_EN = re.compile(rf'\b(?:for|before|during|on|of) (?:my|our|this|the) {_TRIP_NOUN}\b')
_JOURNEY_SETTING_ZH = re.compile(r'(?:再|然后)(?:安排|规划)(?:一下)?行程')
_GIVEN_EN = re.compile(
    r"(?:i|we) (?:(?:have|hereby|already) )*(?:authori[sz]e[sd]?|agreed?|approved?|consent(?:ed)?)(?: you)?(?: to)? "
    r'(?:creat|open|start|mak)')
_GIVEN_ZH = re.compile(r'我们?(?:之前)?(?:已经?)?(?:同意|批准|授权|允许)你?(?:创建|新建|建立|开)')
_CONDITION = re.compile(
    r"\b(?:until|till|unless|if|when|once|after|before|wait|first|not|never|only|yet)\b|n't|"
    r'不|没|别|勿|再|后|(?<![之以])前|才|等|如果|只有')


def _decision_on_journey(sentence):
    sentence = sentence.strip()
    if (_GIVEN_EN.match(sentence) or _GIVEN_ZH.match(sentence)) and not _CONDITION.search(sentence):
        return False
    sentence = _JOURNEY_SETTING_ZH.sub('', _JOURNEY_SETTING_EN.sub('', sentence))
    return bool((_DECISION_EN.search(sentence) and _JOURNEY_EN.search(sentence))
                or (_DECISION_ZH.search(sentence) and _JOURNEY_ZH.search(sentence)))


def journey_read_only(text):
    words = ' '.join(text.split())
    if _READ_ONLY.search(words) or _NO_PERMISSION.search(words):
        return True
    if any(_decision_on_journey(part) for part in re.split(r'[.!?。！？;；]', words.casefold())):
        return True
    # A wait instruction can share a clause with a pace preference.
    if any(_WAIT_FOR_OWNER.search(part.strip()) or _waits_for_decision(part)
           for part in re.split(r'[.!?。！？;；]', words)):
        return True
    remaining = re.sub(r'[^.,!?;。！？；，\n]+', _exclude_fact_or_preference, text)
    remaining = ' '.join(remaining.split())
    if _NO_WRITE_ZH.search(remaining) or _NO_WRITE_EN.search(remaining) or planning_withdrawn(remaining):
        return True
    return any(_holds_write(part.strip()) for part in re.split(r'[.!?。！？;；]', remaining))


# The router sends even "plan my homework" to the old chain. Here the request must target a trip,
# or bind a travel action to a recognised destination (@). A time or companion may follow it,
# but "visit China Daily online" is not a visit to China.
_AFTER_PLACE = (
    r'(?=$| (?:with|next|this|from|starting|during|in|on|tomorrow|soon|please)\b|'
    r' for (?:me|us|next|this|(?:my|our) (?:family|parents|kids|children|friends)|'
    rf'(?:a|{NUMBER}) (?:weeks?|days?|months?|family|adults?|people|kids)|(?:{NUMBER})(?: of us)?$)\b)')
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
    rf'去@(?:(?:旅行|旅游|游玩|玩|逛)(?:(?:{NUMBER}|几)(?:天|日|周))?)?$|'
    rf"(?:(?:i|we) (?:want|plan|would like) to|(?:i|we)'d like to|let's) spend {_DAYS} in @{_AFTER_PLACE}|"
    rf'(?:i would like |we have ){_DAYS} in @{_AFTER_PLACE}|'
    r"(?:(?:i|we) (?:will|(?:plan|want|would like) to) (?:visit|travel to|go to)|(?:i am|i'm|we are|we're) "
    r'(?:visiting|travelling to|traveling to|going to|planning a trip to)) @' + _AFTER_PLACE)
_ADVICE = re.compile(
    r"(?:(?:it is |it's |for )?my )?first (?:time in|trip to|visit to) @|(?:这是我|我)?第一次[去来]@|"
    r'(?:去|来)@(?:旅行|旅游)(?:需要注意什么|有什么建议)|'
    rf'(?:what (?:should|can|could) (?:i|we) (?:see|visit|do)(?: with {_DAYS})?|'
    rf'how (?:should|can|could) (?:i|we) spend {_DAYS}|(?:what are (?:some |the )?)?'
    rf'(?:things to do|places to visit|must-see sights|tourist attractions)) in @(?: for {_DAYS})?|'
    r'(?:(?:any )?travel tips|what should i pack) for @|@(?:有什么好玩的|怎么玩|有哪些景点)')


def travel_request(text, cities):
    from .lio_exploration_profile import _PLAN_CONTEXT
    from .lio_flow_intake import _META_REQUEST
    from .lio_plan_understanding import _original_clauses, _quoted_source, _source_sentence

    # _source_sentence expects a capital after a period. Host input is already case-folded.
    # Keep the offsets used for quoted spans and the whole-turn refusal check above this layer.
    text = re.sub(r'\.(?=\s+[a-z一-鿿])', '。', text)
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
    clause = re.sub(r'^(?:请问)?(?:能不能|能否|能|可不可以|可以)(?=帮|给|为|规划|安排)', '', clause).removesuffix('吗')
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


# ---------------------------------------------------------------- edit_trip (CJ_LIO_HARNESS_TRIP_EDIT)

# One proposal per traveler message: the write key is account, message, kind and this target.
_LABEL = '行程修改建议'
NOT_AN_EDIT = ('The arguments of this call were not {"ops": [...]}, so nothing was proposed. Send the call again with one '
               'JSON object holding only ops.')


KEEP = ('这份改动会删掉或换掉几项旅客自己定的安排，而旅客这句话里没有提到它们。重新安排时把这些保留下来，只改旅客点名的和你新加的；'
        '不确定要换哪几项，就问旅客一句。')


def _drops_unnamed(journeys, ops, request, state):
    """#2426: a re-plan keeps what the traveler settled. True when one proposal would remove or replace two or more items
    of theirs (origin `user`: edited by them or confirmed by them) that their message does not name. A single item may be
    pointed at without its name ("the second one"); the traveler sees it in the diff before anything changes."""
    handles_of = [op.get('item') for op in ops if type(op) is dict and op.get('op') in ('remove_item', 'replace_item')]
    if len(handles_of) < 2:
        return False
    from cj_trip.journey import handles
    snapshot = journeys.store.read_snapshot(as_of=state.stretch.started_at)
    if snapshot is None or snapshot.document is None:
        return False
    mapping, items = handles(snapshot), {item['id']: item for item in snapshot.document['items']}
    said = request.text.casefold()
    unnamed = set()
    for handle in handles_of:
        item = items.get(mapping.get(handle)) if type(handle) is str else None
        if item is None or snapshot.origins.get(item['id'], 'user') != 'user':
            continue
        place = item.get('place')
        names = [item['text']] + ([place.get('name_zh'), place.get('name_en')] if type(place) is dict else [])
        if not any(type(name) is str and name.strip() and name.casefold() in said for name in names):
            unnamed.add(item['id'])
    return len(unnamed) >= 2


def edit_tool():
    from cj_trip.journey_tool import EDIT_TRIP_TOOL
    return EDIT_TRIP_TOOL


def edit_trip(database, run, call, request, state, *, ops=_ops):
    """One edit_trip call of the model: a pending proposal through TripSavePort (#2690), never a change to the Trip. The
    handles are read on the snapshot section 4 showed. What the model gets back is fixed text and P4's reasons in words:
    no proposal reference, action id or item id."""
    import json
    from cj_trip.journey_tool import parse_arguments
    from .composition import CompositionUnavailable
    from .lio_trip_save import TripSavePort
    try:
        arguments = json.loads(call.arguments)
        proposed = parse_arguments(arguments)
    except (TypeError, ValueError):
        return ToolResult(NOT_AN_EDIT, ok=False)
    if state.stretch is None:
        return ToolResult(UNAVAILABLE, ok=False)
    try:
        journeys = ops(database, request.account)
        port = TripSavePort(request, journeys, n=1, handles_as_of=state.stretch.started_at)
        action = write_action(request, 'trip_save', _LABEL, EDIT_TARGET, arguments)
        if _drops_unnamed(journeys, proposed, request, state):
            # Refuse a new destructive edit, but report the original outcome on a retry.
            status = port.existing(action)
            if status is None:
                return ToolResult(NOT_SAVED + KEEP, ok=False)
        else:
            # Once submitted the turn must never fall back to the old chain.
            run.begun += 1
            status = perform(port, action)
    except CompositionUnavailable as error:
        _failed('edit', error)   # raised before anything is stored (0073 not applied)
        return ToolResult(UNAVAILABLE, ok=False)
    except Exception as error:
        _failed('edit', error)
        return ToolResult(UNKNOWN, ok=False)
    if status.state == 'proposed':
        return ToolResult(PROPOSED)
    if status.state == 'done':
        return ToolResult(ACCEPTED)
    if status.state == 'failed':
        return ToolResult(NOT_SAVED + (status.reason or ''), ok=False)
    return ToolResult(UNKNOWN, ok=False)


def write_reader(database, *, enabled=trip_edit_enabled, ops=_ops):
    """HarnessState's `write_reader`: the status lines of the proposals this stretch's RUNs made, as they stand now. A read
    that fails gives none, and with no status line nothing may be called saved (checks.write_claims)."""
    def read(scope, run_ids):
        if not run_ids or not enabled():
            return ()
        try:
            journeys = ops(database, scope)
            with journeys.repository.transaction() as cur:
                cur.execute("SELECT status,status='pending' AND expires_at>clock_timestamp() FROM cj_trip_ops_proposal "
                            'WHERE scope=%s AND message_scope=%s AND run_id=ANY(%s) '
                            "AND (scope,journey_id) IN (SELECT scope,journey_id FROM cj_journey WHERE state='active') "
                            'ORDER BY created_at DESC,proposal_id LIMIT 8',
                            (journeys.scope, scope, list(run_ids)))
                rows = cur.fetchall()
        except Exception as error:
            _failed('writes', error)
            return ()
        return tuple(_status(status, live) for status, live in reversed(rows))

    return read


def _status(status, live):
    from .lio_trip_save import _FAILED
    if status == 'accepted':
        return WriteStatus('trip_save', '旅客确认的行程改动', 'done')
    if live:
        return WriteStatus('trip_save', _LABEL, 'proposed')
    return WriteStatus('trip_save', _LABEL, 'failed', _FAILED.get(status, _FAILED['expired']))
