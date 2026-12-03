"""F1 (61, #2374): a stand-alone route question gets only itself as answer context.

The ordinary answer's context (`local_lio_national.readonly_answer_context`) carries every earlier user original of
the conversation. After "上海三日" had been planned, a later "从人民广场怎么去外滩？" was answered by continuing the
itinerary. Behind CJ_LIO_PRACTICAL_STANDALONE (off by default; off, the context is exactly as before), a route
question that names BOTH ends itself is answered from itself alone, like the questions `standalone_question` covers.

First version, deliberately narrow (review of #2375: every rule that looked for words pointing back was incomplete).
Only the shapes "从A怎么去B", "A到B怎么去/坐几号线/要多久", "how do I get from A to B" / "to B from A" count, and both
A and B must be names the code can recognise: a known city, or a place name ending in a place suffix (站, 机场, 广场,
路, 街, 门, 塔, 寺 …; Station, Airport, Square, Road …) that does not start with a pointing word (该, 此, 另, 那 …;
the latter, final …). One named end, a city-level generic (火车站, 市中心), a payment or taxi question: context kept.
Missing a stand-alone question costs nothing (the answer is as today); dropping context it needs does.
"""
import os
import re

from .lio_planning_grounding import PLAN_REQUEST
from .lio_positive_trip import known_city_term

SWITCH = 'CJ_LIO_PRACTICAL_STANDALONE'

_ZH_PLACE = r'[\u4e00-\u9fff]{2,12}'
_ZH_ASK = r'(?:怎么(?:去|走|过去|坐车|坐地铁|坐)|坐几号线|坐地铁要多久|要多久|多远|坐什么车)'
_ZH_SHAPES = (
    re.compile(rf'从?(?P<a>{_ZH_PLACE}?)(?:到|去)(?P<b>{_ZH_PLACE}?){_ZH_ASK}'),
    re.compile(rf'(?:怎么|如何)从(?P<a>{_ZH_PLACE}?)(?:去|到)(?P<b>{_ZH_PLACE})'),
    re.compile(rf'从(?P<a>{_ZH_PLACE}?)(?:怎么|如何)(?:去|到)(?P<b>{_ZH_PLACE})'),
)
_EN_PLACE = r"(?:the )?(?:[A-Z][A-Za-z'’-]*)(?: [A-Z][A-Za-z'’-]*){0,4}"
_EN_TAIL = r'(?i: by (?:metro|subway|bus|train|taxi))?'
_EN_ASK = r'(?i:how (?:do|can|should) (?:i|we) get|how to get)'
# Case matters for the place names (a capital starts every word), so only the asking words ignore case.
_EN_SHAPES = (
    re.compile(rf'{_EN_ASK} (?i:from) (?P<a>{_EN_PLACE}) (?i:to) (?P<b>{_EN_PLACE}){_EN_TAIL}'),
    re.compile(rf'{_EN_ASK} (?i:to) (?P<b>{_EN_PLACE}) (?i:from) (?P<a>{_EN_PLACE}){_EN_TAIL}'),
)
_ZH_SUFFIX = ('站', '机场', '广场', '路', '街', '门', '塔', '寺', '公园', '大学', '医院', '博物馆', '古镇', '景区')
# Well-known names too short for a suffix to show they are names.
_ZH_LANDMARKS = {'外滩', '故宫', '长城', '豫园', '西湖', '迪士尼', '颐和园', '鸟巢', '兵马俑'}
_EN_SUFFIX = ('station', 'airport', 'square', 'road', 'street', 'gate', 'tower', 'temple', 'park', 'university',
              'museum', 'bund', 'palace')
_ZH_POINTING = ('该', '此', '另', '其', '同', '上述', '最', '下', '前', '原', '那', '这', '它', '刚', '回', '我', '你',
                '他', '她', '朋友', '酒店', '集合', '会场', '晚餐', '午餐', '早餐')
_EN_POINTING = re.compile(r"\b(?:latter|former|final|last|first|second|next|other|remaining|same|previous|aforementioned|"
                          r"hotel|airbnb|venue|day|my|our|your|their|it|there|here|this|that)\b", re.I)
# Generic places a city has many of: never a name on their own.
_ZH_GENERIC = {'火车站', '汽车站', '地铁站', '公交站', '高铁站', '机场', '市中心', '广场', '公园', '医院', '大学', '博物馆',
               '景区', '古镇', '步行街', '老街'}
_EN_GENERIC = re.compile(r'^(?:the )?(?:(?:train|bus|metro|subway|railway) )?(?:station|airport|square|park|museum|'
                         r'hospital|university|temple|tower|gate|road|street)$', re.I)


def practical_standalone_enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit ' + SWITCH + ' value required')
    return value == 'on'


def _zh_name(place):
    if not place or place in _ZH_GENERIC or place.startswith(_ZH_POINTING) or '的' in place:
        return False
    return (place in _ZH_LANDMARKS or known_city_term(place)
            or any(place.endswith(suffix) and len(place) > len(suffix) for suffix in _ZH_SUFFIX))


def _en_name(place):
    if not place or _EN_GENERIC.fullmatch(place) or _EN_POINTING.search(place):
        return False
    words = place.removeprefix('the ').split()
    if not all(word[:1].isupper() for word in words):
        return False
    last = words[-1].casefold()
    return known_city_term(place.removeprefix('the ')) or (last in _EN_SUFFIX and len(words) > 1) or last == 'bund'


def practical_question(text):
    """A route question that names both ends itself: "从A怎么去B", "A到B坐几号线", "how do I get from A to B"."""
    text = text.strip().rstrip('?？。.!！').strip()
    if not text or PLAN_REQUEST.match(text):
        return False
    for shape in _ZH_SHAPES:
        match = shape.fullmatch(text)
        if match is not None and _zh_name(match['a']) and _zh_name(match['b']):
            return True
    for shape in _EN_SHAPES:
        match = shape.fullmatch(text)
        if match is not None and _en_name(match['a']) and _en_name(match['b']):
            return True
    return False


def practical_standalone(text):
    """True when CJ_LIO_PRACTICAL_STANDALONE=on and `text` is a stand-alone route question."""
    return practical_standalone_enabled() and practical_question(text)
