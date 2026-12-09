"""The intent table (#2652): one place that says, for each kind of message, how it is recognised, what must be
known first, which instruction pack and tools it gets, how many steps, which thinking effort and which output
contract. It replaces the branch chain, the nine intake versions and the three separate keyword tables.

The rows follow the planning document and the old chain's own recognisers; every recogniser is measured on the
routing set (eval/lio_routing, #2688) and each message the rules get wrong is listed there. The list of rows is
settled by the error analysis (#2649). A row stays only while a question in the regression set needs it.
"""
from dataclasses import dataclass
import re

TABLE_VERSION = 'intents.1'
CHANNELS = ('model', 'program', 'fixed', 'fixed_only', 'legacy')
# The tools the model can call today (real_services.NATIONAL_TOOLS); #2658 regroups them.
TOOL_NAMES = ('place_search', 'place_detail', 'place_route', 'weather', 'fact', 'visitor_fact')
CONTRACTS = {
    # key: the elements an answer of this kind must carry; checked by code in #2656.
    'plain': (),
    'policy': ('conclusion', 'conditions', 'source', 'checked_on', 'official_channel'),
    'how_to_get_there': ('conclusion', 'steps', 'payment', 'fallback'),
    'fixed_safety': ('action_first',),
}
_I = re.I


@dataclass(frozen=True)
class Intent:
    key: str
    # 'model' the tool loop | 'program' code answers | 'fixed' reviewed lines first, then the model |
    # 'fixed_only' reviewed lines and no model call | 'legacy' the old chain
    channel: str
    patterns: tuple = ()  # any match makes this row a candidate
    unless: tuple = ()  # same keyword, different need: any match rules this row out
    needs: tuple = ()  # what must be known before answering; a missing one is asked, one at a time
    pack: str | None = None
    aux_packs: tuple = ()
    tools: tuple = ()
    step_limit: int = 2
    effort: str = 'low'
    contract: str = 'plain'
    risk: str = 'low'


def _p(*patterns):
    return tuple(re.compile(pattern, _I) for pattern in patterns)


INTENTS = (
    # Recognised by the safety gate, never by its own keywords (#2661 writes the fixed lines and the violations).
    Intent('emergency', 'fixed', tools=('visitor_fact',), step_limit=2, contract='fixed_safety', risk='high'),
    # A request the gate turns down (#2661): the answer is the reviewed sentence and nothing else; no model call.
    Intent('decline', 'fixed_only', contract='fixed_safety', risk='high'),
    # Remember, change, forget, "don't note this" / "what do you remember about me": code does it and reports the real
    # result. Neither row has keywords here: which messages are memory instructions is decided by the memory line's own
    # recogniser (ports.memory_intent, #2660), tested there on both sides, and only for a message that is nothing else.
    Intent('memory_command', 'program'),
    Intent('memory_query', 'program'),
    # Greeting and "who are you": the approved fixed replies of the old chain.
    Intent('about_lio', 'program'),
    # Recognised by lio_entry_rules.entry_question; the entry-rules card is the only source of the conclusion. `unless`:
    # a stay that has already run out is not an entry question (the pack says so too), and neither is a traveler who
    # only mentions that the visa is done.
    Intent('entry_policy', 'model', needs=('nationality',), pack='entry-policy', tools=('fact', 'visitor_fact'),
           step_limit=2, contract='policy', risk='high', unless=_p(
               r'(?:签证|停留期?|居留)[^。？！?!]{0,8}(?:过期|到期了|超期|逾期)|逾期(?:停留|滞留)',
               r'\boverstay\w*|\bvisa (?:has |is |had )?(?:expired|run out)\b',
               r'签证(?:已经|都)?(?:办好|办完|拿到|下来)了|\b(?:have|got) my visa (?:sorted|ready|already|approved)\b')),
    # Planning and changing a trip stay on the old chain until #2644 gives the new one a trip object. Kept broad on
    # purpose: a message sent back by mistake is answered as it is today, one kept by mistake changes no trip.
    Intent('trip_plan', 'legacy', patterns=_p(
        r'规划|行程|攻略|计划|安排|日程|保存|存到|存入|换成|替换|撤销|排一下|排个',
        r'[0-9一二三四五六七八九十两]+\s*(?:天|日)(?:游|的|行)?|第\s*[0-9一二三四五六七八九十两]+\s*天',
        r'\b(?:itinerary|plan(?:ning)?|schedule|save (?:it|this|that|the)|\d+[- ]days?|undo)\b',
        r'\bday (?:one|two|three|four|five|six|seven|\d+)\b|\b(?:one|two|three|four|five|six|seven|\d+)(?: \w+)? days? in\b',
        r'\bput (?:a|the|my) trip together\b|\b(?:replace|swap|switch)\b[^.?!]{0,60}\b(?:with|for|to)\b'),
        unless=_p(r'计划生育')),
    Intent('city_transport', 'model', patterns=_p(
        r'怎么(?:去|到|走|坐)|地铁|公交|打车|出租车|网约车|滴滴|机场(?:到|去)|到机场|去机场|坐车|找路|司机',
        r'\bhow (?:do|can|should) (?:i|we) get (?:to|from|there|around|back|a (?:taxi|cab|ride))\b',
        r'\b(?:metro|subway|taxis?|cabs?|didi|bus(?:es)?|drivers?|directions)\b|\bget(?:ting)? around\b',
        r'\b(?:from|to) (?:the |[A-Z]\w+ )?airport\b|\bfastest way (?:from|to)\b'),
        tools=('place_search', 'place_detail', 'place_route', 'visitor_fact'), step_limit=4, contract='how_to_get_there'),
    Intent('payment', 'model', patterns=_p(
        r'支付宝|微信支付|付款|支付|现金|刷卡|信用卡|绑卡|换钱|取现',
        r'\b(?:alipay|wechat pay|pay(?:ing|ment)?|cash|credit card|debit card|bank card|atm|mastercard)\b',
        r'\b(?:link(?:ing)?|add(?:ing)?|bind(?:ing)?) (?:a|my|the) card\b'),
        tools=('visitor_fact',), step_limit=2),
    Intent('food', 'model', patterns=_p(
        r'吃|餐厅|饭店|小吃|菜单|点菜|素食|清真|忌口|辣',
        r'\b(?:eat|food|restaurants?|menu|breakfast|lunch|dinner|vegetarian|vegan|halal|spicy|dish(?:es)?)\b'),
        unless=_p(r'吃惊|吃力|吃亏'),
        tools=('place_search', 'place_detail', 'visitor_fact'), step_limit=3),
    Intent('weather', 'model', patterns=_p(
        r'天气|下雨|气温|冷不冷|热不热',
        r'\b(?:weather|rain(?:ing|y)?|temperature|forecast)\b',
        r'\b(?:is|will) it (?:going to )?(?:be )?(?:hot|cold|warm|humid|windy|snow\w*)\b'),
           tools=('weather',), step_limit=2),
    # Everything else, and any message that fits more than one of the rows above: no pack, every tool, never
    # "out of scope".
    Intent('general', 'model', tools=TOOL_NAMES, step_limit=4),
)
BY_KEY = {intent.key: intent for intent in INTENTS}
GENERAL = BY_KEY['general']


def validate(intents=INTENTS, packs=None):
    """The table is checked once at import: a row that names a missing pack, tool or contract never ships."""
    if packs is None:
        from .packs import PACKS as packs
    from .data import EFFORTS
    keys = [intent.key for intent in intents]
    if len(set(keys)) != len(keys) or keys[-1] != 'general':
        raise ValueError('intent keys')
    for intent in intents:
        if (intent.channel not in CHANNELS or intent.contract not in CONTRACTS or intent.effort not in EFFORTS
                or not 1 <= intent.step_limit <= 8 or len(intent.aux_packs) > 2
                or any(key not in packs for key in (*((intent.pack,) if intent.pack else ()), *intent.aux_packs))
                or any(tool not in TOOL_NAMES for tool in intent.tools)
                or intent.channel in ('program', 'legacy', 'fixed_only') and (intent.pack or intent.tools)):
            raise ValueError('intent row: ' + intent.key)


validate()
