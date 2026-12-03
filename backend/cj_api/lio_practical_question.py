"""F1 (61, #2374): a stand-alone practical question gets only itself as answer context.

The ordinary answer's context (`local_lio_national.readonly_answer_context`) carries every earlier user original of
the conversation. After "上海三日" had been planned, a later "从人民广场怎么去外滩？" was answered by continuing the
itinerary. Behind CJ_LIO_PRACTICAL_STANDALONE (off by default; off, the context is exactly as before), a question that
is about getting somewhere or paying, names no plan and points at nothing said earlier, is answered from itself alone,
like the questions `standalone_question` already covers.

The rule is code, never the model's: it only ever drops earlier context for a short, self-contained question. Any word
that could lean on what came before (a plan, a day of it, "there", "my hotel", "you suggested") keeps the context, and
the question must carry its own names: a Chinese question has no 的 and no people in it; an English one has a proper
name and no person word beyond the asking "I".
"""
import os
import re

from .lio_planning_grounding import PLAN_REQUEST

SWITCH = 'CJ_LIO_PRACTICAL_STANDALONE'
# A longer message usually carries more than one ask; it keeps its context.
MAX_LENGTH = 80

# Only the shape of a "how do I get / pay" question counts; a bare 机场, 公交 or "pay" is not enough.
_ROUTE = re.compile(
    r'(?:怎么|如何|怎样)(?:去|走|到|过去|坐车|坐|乘|换乘)|(?:怎么|如何|怎样)从[^，,。？?！!]{1,20}(?:去|到)|坐(?:地铁|公交|高铁|火车|动车|轮渡|大巴|机场大巴)|几号线|'
    r'(?:地铁|公交|高铁|火车|动车|大巴)(?:能到|可以到|怎么)|(?:去|到)[^，,。？?！!]{1,20}(?:多远|多久|要多长时间)|'
    r'\bhow (?:do|can|should|would) (?:i|we) get (?:to|from)\b|\bhow to get (?:to|from)\b|'
    r'\bby (?:metro|subway|bus|train|taxi)\b|\bhow long does it take to get\b|\bwhich (?:metro |subway )?line\b', re.I)
_PAY = re.compile(
    r'支付宝|微信支付|怎么付|如何支付|(?:能|可以)(?:用|刷)[^，,。？?]{0,8}(?:卡|支付|付)|'
    r'\balipay\b|\bwechat\s*pay\b|\b(?:apple|google|samsung)\s*pay\b|\bpay (?:with|by|in cash)\b|\bpay for (?:the )?(?:metro|subway|bus|taxi|train|tickets?)\b', re.I)
_TAXI = re.compile(r'打车|叫车|出租车|网约车|滴滴|\bdidi\b|\b(?:take|get|call|book|hail) (?:a )?(?:taxi|cab)\b|\btaxis?\b', re.I)
# Anything that could lean on earlier words keeps the context: a plan or a day of it, any 这/那, an ordinal, a hotel,
# "it", "there", "the <generic noun>". Missing a stand-alone question costs nothing; dropping context it needs does.
_REFERS = re.compile(
    r'行程|规划|计划|安排|攻略|这|那|它|他们|她们|刚|之前|前面|上面|上次|你说|你推荐|你提到|酒店|住的|朋友家|'
    r'(?:订|约|定|选|去过|看中)(?:的|好的|了的)|的地方|吃饭|\b(?:dinner|lunch|breakfast)\b|'
    r'\b(?:we|i|you)(?: just)? (?:booked|reserved|chose|picked|visited|saw|liked)\b|'
    r'第[一二三四五六七八九十\d]+|[上下]一?个|[一二三四五六七八九十两\d]+\s*(?:天|日)|顺便|再去|'
    r'\b(?:itinerary|plan|planned|schedule|trip|day\s*\d+|there|here|it|its|them|that|this|these|those|same|'
    r'first|second|third|fourth|fifth|last|next|other|previous|earlier|above|again|hotel|you (?:mentioned|suggested|recommended|said))\b|'
    r'\bthe (?:place|spot|restaurant|museum|shop|store|park|temple|station|area|one|ones|mall|bar|hospital|attraction|sight)\b|'
    r'\b\d+[- ]?days?\b|\b(?:my|our) (?:place|room|stay)\b|\b(?:go|get|come|head)(?:ing)? back\b|\bback (?:to|there|home)\b|'
    r'\b(?:to|from|at|near) (?:a |an )?(?:restaurant|museum|park|mall|bar|hospital|temple|station|attraction|sight|shop|store)s?\b|'
    # 去/到/从 straight onto a generic place with no name in front ("去博物馆", "从景点"), and any 回 (going back)
    r'(?:去|到|从)(?:一下|一趟)?(?:餐厅|饭店|饭馆|馆子|店|博物馆|美术馆|展览馆|景点|景区|商场|商店|超市|酒吧|医院|公园|寺庙|寺|庙|'
    r'车站|地方|住处|民宿|宾馆|旅馆|市场)(?=$|怎么|如何|坐|乘|打车|要|多|吗|呢|[？?，,。！!\s])|回(?:去|来|到)?', re.I)


# Beyond the words above, a question stands alone only when it carries its own names (review of #2375: listing the
# words that point back is never complete, so the cue is required, not just the pointer word forbidden).
_CJK = re.compile(r'[\u4e00-\u9fff]')
# Chinese: no 的 (every "我想去的 / 朋友推荐的 / 市中心的" place leans on something) and no people in the question.
_ZH_LEANS = re.compile(r'的|我们|咱们|我想|我要|我刚|朋友|别人|他|她|大家|一起')
# English: the asking frame's own "I" is allowed; any other person word leans on the conversation.
_EN_FRAME = re.compile(r'\b(?:how|where|what|which|when)\s+(?:do|can|should|would|could)\s+I\b|'
                       r'\b(?:can|could|should|do|may)\s+I\b|^\s*I\s+(?:need|want) to (?:get|go|pay)\b', re.I)
_EN_PERSON = re.compile(r"\b(?:I|I'm|I've|I'd|me|my|mine|we|we're|us|our|you|your|they|them|their|he|she|his|her)\b", re.I)
# ...and a proper name somewhere after the first word ("the Bund", "People's Square", "Alipay", "Didi").
_EN_NAME = re.compile(r"(?<!^)(?<![.?!]\s)\b(?!I\b)[A-Z][A-Za-z'’-]+")


def _names_itself(text):
    if _CJK.search(text):
        return _ZH_LEANS.search(text) is None
    rest = _EN_FRAME.sub(' ', text)
    return _EN_PERSON.search(rest) is None and _EN_NAME.search(text.strip()) is not None


def practical_standalone_enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit ' + SWITCH + ' value required')
    return value == 'on'


def practical_question(text):
    """A short question about getting somewhere, a taxi or paying that names no plan and points at nothing earlier."""
    text = text.strip()
    if not text or len(text) > MAX_LENGTH:
        return False
    if not (_ROUTE.search(text) or _TAXI.search(text) or _PAY.search(text)):
        return False
    return _REFERS.search(text) is None and PLAN_REQUEST.match(text) is None and _names_itself(text)


def practical_standalone(text):
    """True when CJ_LIO_PRACTICAL_STANDALONE=on and `text` is a stand-alone practical question."""
    return practical_standalone_enabled() and practical_question(text)
