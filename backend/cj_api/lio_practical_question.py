"""F1 (61, #2374): a stand-alone route question gets only itself as answer context.

The ordinary answer's context (`local_lio_national.readonly_answer_context`) carries every earlier user original of
the conversation. After "上海三日" had been planned, a later "从人民广场怎么去外滩？" was answered by continuing the
itinerary. Behind CJ_LIO_PRACTICAL_STANDALONE (off by default; off, the context is exactly as before), a route
question that names BOTH ends itself is answered from itself alone, like the questions `standalone_question` covers.

First version, deliberately narrow (review of #2375: every rule that looked for words pointing back was incomplete).
Only the shapes "从A怎么去B", "A到B怎么去/坐几号线/要多久", "how do I get from A to B" / "to B from A" count, and both
A and B must be, whole, a known city or a name on the `_LANDMARKS` list. No suffix or capital letter is taken as a
name. One named end, anything not on the list, a payment or taxi question: context kept.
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
# Both ends must be a known city or on this list, by name, nothing inferred (Opus review of #2375: a suffix such as
# 站/门/Station only says "a place", not which one; 第二站, 东门, the Nearest Station all need the conversation).
_LANDMARKS = frozenset(name.casefold() for name in (
    '外滩', '人民广场', '浦东机场', '浦东国际机场', '虹桥机场', '虹桥火车站', '上海虹桥站', '上海站', '上海南站', '豫园',
    '南京东路', '南京路步行街', '迪士尼', '上海迪士尼', '东方明珠', '陆家嘴', '新天地', '田子坊', '静安寺',
    '故宫', '天安门', '天安门广场', '长城', '八达岭长城', '颐和园', '首都机场', '大兴机场', '北京站', '北京南站',
    '北京西站', '王府井', '鸟巢', '西湖', '杭州东站', '成都东站', '春熙路', '宽窄巷子', '兵马俑', '广州塔',
    'the Bund', "People's Square", 'Pudong Airport', 'Pudong International Airport', 'Hongqiao Airport',
    'Hongqiao Railway Station', 'Yu Garden', 'Nanjing Road', 'Lujiazui', 'Xintiandi', 'Shanghai Disneyland',
    'Disneyland Shanghai', 'Oriental Pearl Tower', 'Tiananmen Square', 'the Forbidden City', 'Forbidden City',
    'the Great Wall', 'Great Wall', 'Summer Palace', 'Beijing Capital Airport', 'Beijing South Station',
    'Beijing West Station', 'West Lake', 'Chengdu East Station', 'Canton Tower'))


def _named(place):
    """A known city or a listed landmark, compared whole; anything else keeps the conversation's context."""
    if not place:
        return False
    return place.casefold() in _LANDMARKS or known_city_term(place.removeprefix('the '))


def practical_standalone_enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit ' + SWITCH + ' value required')
    return value == 'on'


def practical_question(text):
    """A route question that names both ends itself: "从A怎么去B", "A到B坐几号线", "how do I get from A to B"."""
    text = text.strip().rstrip('?？。.!！').strip()
    if not text or PLAN_REQUEST.match(text):
        return False
    for shape in _ZH_SHAPES:
        match = shape.fullmatch(text)
        if match is not None and _named(match['a']) and _named(match['b']):
            return True
    for shape in _EN_SHAPES:
        match = shape.fullmatch(text)
        if match is not None and _named(match['a']) and _named(match['b']):
            return True
    return False


def practical_standalone(text):
    """True when CJ_LIO_PRACTICAL_STANDALONE=on and `text` is a stand-alone route question."""
    return practical_standalone_enabled() and practical_question(text)
