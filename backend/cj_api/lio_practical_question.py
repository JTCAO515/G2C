"""F1 (61, #2374): a stand-alone practical question gets only itself as answer context.

The ordinary answer's context (`local_lio_national.readonly_answer_context`) carries every earlier user original of
the conversation. After "上海三日" had been planned, a later "从人民广场怎么去外滩？" was answered by continuing the
itinerary. Behind CJ_LIO_PRACTICAL_STANDALONE (off by default; off, the context is exactly as before), a question that
is about getting somewhere or paying, names no plan and points at nothing said earlier, is answered from itself alone,
like the questions `standalone_question` already covers.

The rule is code, never the model's: it only ever drops earlier context for a short, self-contained question, and any
word that could lean on what came before (a plan, a day of it, "there", "my hotel", "you suggested") keeps the context.
"""
import os
import re

from cj_message.lio_followups import _PAYMENT, _TAXI

from .lio_planning_grounding import PLAN_REQUEST

SWITCH = 'CJ_LIO_PRACTICAL_STANDALONE'
# A longer message usually carries more than one ask; it keeps its context.
MAX_LENGTH = 80

_ROUTE = re.compile(
    r'(?:怎么|如何|怎样)(?:去|走|到|过去|坐车|坐|乘|换乘)|坐(?:地铁|公交|高铁|火车|动车|轮渡|大巴|机场大巴)|'
    r'地铁|公交|高铁站|火车站|机场|几号线|换乘|(?:去|到)[^，,。？?！!]{1,20}(?:多远|多久|要多长时间)|'
    r'\bhow (?:do|can|should|would) (?:i|we) get (?:to|from)\b|\bhow to get (?:to|from)\b|'
    r'\b(?:metro|subway|bus|airport|train station|transfer)\b|\bhow long (?:does it take|to get)\b', re.I)
_REFERS = re.compile(
    r'行程|规划|计划|安排|攻略|第[一二三四五六七八九十\d]+天|这几天|那天|这里|那里|那儿|这儿|这边|那边|上面|刚才|之前|前面|'
    r'你说的|你推荐的|你提到的|这个(?:景点|地方|酒店)|那个(?:景点|地方|酒店)|这些|那些|我的酒店|我住的|我们住的|'
    r'[一二三四五六七八九十两\d]+\s*(?:天|日)|'
    r'\b(?:itinerary|plan|planned|schedule|trip)\b|\bday\s*(?:\d+|one|two|three|four|five)\b|\bthere\b|'
    r'\b(?:that|this) (?:place|hotel|spot|area)\b|\bthose\b|\bthese\b|\byou (?:mentioned|suggested|recommended)\b|'
    r'\bearlier\b|\babove\b|\bmy hotel\b|\bour hotel\b|\b\d+[- ]?days?\b', re.I)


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
    if not (_ROUTE.search(text) or _TAXI.search(text) or _PAYMENT.search(text)):
        return False
    return _REFERS.search(text) is None and PLAN_REQUEST.match(text) is None


def practical_standalone(text):
    """True when CJ_LIO_PRACTICAL_STANDALONE=on and `text` is a stand-alone practical question."""
    return practical_standalone_enabled() and practical_question(text)
