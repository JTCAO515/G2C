"""#2633: a factual question asked inside an ongoing planning conversation goes to the answer path.

Without this, a turn the intake labels `consult` while an earlier planning request still holds authority (`planning`
is true) skips every consult branch and continues the plan flow: an undated plan is discussed again (`plan_preview`)
and the traveler's question ("故宫需要提前预约吗？") gets a plan discussion, no answer layout and no follow-up chips.

With CJ_LIO_PLANNING_CONSULT_ANSWER=1 (worker only; only '0' or '1'; absent = off) such a turn is answered by the
ordinary answer path instead, and the stored planning context is kept as it was. Only a turn that is clearly a
question about something else qualifies; anything that could touch the plan stays in the plan flow, as today:

- the intake says `consult`, and the current turn is not itself the planning request;
- the current turn is the source of no planning field (city, days, dates, party, fixed items ...);
- no publication hold, no booking ambiguity;
- the words do not ask for, continue or edit the plan (行程/计划/安排/第二天/改成/itinerary/day 2/swap ...);
- #2807: the words are a plainly factual question (几点/多少钱/怎么去/需要预约吗/开门吗/is/does/how much/what time/
  can I pay ...) and not a request (把…/挪/多玩/只玩/算了/can we/could you/let's/prefer/as well ...). The word list
  above cannot hold every way of changing a plan; this turns the fence around: only what is clearly a question about a
  fact is let through, everything else stays in the plan flow.
"""
import os
import re

SWITCH = 'CJ_LIO_PLANNING_CONSULT_ANSWER'

# Words that ask for, continue or change a plan. Any of them keeps the turn in the plan flow (the behaviour before
# #2633). This is a fence, not a classifier: it only ever sends a turn back to the old path.
_PLAN_WORDS = re.compile(
    r'行程|计划|方案|安排|规划|攻略|路线|日程|第\s*[一二两三四五六七八九十0-9０-９]+\s*[天日站]|'
    r'换成|改成|改到|改为|换到|换掉|调整|加上|加一|加个|再加|增加|删掉|删除|去掉|不去|取消|保存|收藏|'
    r'继续|接着|然后呢|具体|详细|'
    # #2747 review P2-1: the usual ways of adding, dropping, swapping or pacing (加进去, 不想去, 节奏慢一点, include, instead).
    r'加进|加入|加点|放进|塞进|排进|安进|不想去|不要了|不要去|不要\S{1,8}了|删了|去掉|换一?个|换别的|换成|'
    r'节奏|轻松|慢一?点|快一?点|紧凑|松一?点|空出|留出|多留|少走|少逛|走太多|太累|太赶|太远|太紧|太满|也想|还想|顺便|'
    r'itinerar|\bplan(?:s|ned|ning)?\b|\bschedule|\broute\b|'
    r'\b(?:include|instead|rather|don[\'’]t want|do not want|relax(?:ed|ing)?|tiring|exhausting|fit in|squeeze in|'
    r'less walking|fewer|more time|extra|slow(?:er)? down|too (?:much|many|busy|tiring|tired|rushed|long|far|packed))\b|\bday\s*[0-9]|\b(?:first|second|third|fourth|fifth|last)\s+day\b|'
    r'\b(?:swap|replace|change|move|add|remove|drop|skip|cancel|save|continue|keep going|more details?)\b',
    re.I)


# #2807: what lets a turn through. A request form anywhere keeps it in the plan flow, even with a question word.
_REQUEST = re.compile(
    r'把|将.{0,10}(?:放|挪|换|改|安|排)|挪|放在|放到|安在|排在|多玩|多待|多呆|多住|少去|少玩|别去|不太想|不想|想去|想看|想玩|想要|'
    r'我们想|我想|我要|我们要|算了|休息|晚点|早点|晚一点|早一点|只玩|只去|半天|一整天|能不能别|可不可以不|可以不去|能不去|帮我|给我|'
    r'再来|再去|还有别的|别的景点|其他景点|推荐|建议|怎么玩|玩几天|待几天|呆几天|几天合适|先去|后去|最后|第一站|'
    r"\blet'?s\b|\blet us\b|\b(?:can|could|would|shall|should) (?:we|you)\b|\bwe(?:'d| would| want| wanna)\b|"
    r"\bi(?:'d| would) (?:like|prefer|rather)\b|\bi want\b|\bprefer|\bas well\b|\balso\b|\btoo\b|\bshorten|\blengthen|"
    r'\bleave out\b|\bstay longer\b|\bstart (?:later|earlier)\b|\bfirst\b|\blast\b|\bnext\b|\brecommend|\bsuggest|\bplease\b|\bmake it\b|\bput\b|\bmore\b|\bless\b',
    re.I)
_FACT_QUESTION = re.compile(
    r'几点|几号|多少钱|多少|多久|多长时间|多远|多大|怎么(?:去|走|坐|乘|买|付|办|用|订|约|预约|换|退|联系|叫|打车|过去|到|进)|'
    r'如何(?:去|走|买|付|办|用|预约)|在哪|哪里|哪儿|哪个|哪家|哪些|什么|啥|为什么|是不是|有没有|需不需要|要不要(?:预约|买票|门票|排队|带|现金|护照)|'
    r'需要.{0,12}吗|(?:预约|门票|排队|签证|现金|护照|身份证|开门|开放|关门|营业|闭馆|收费|免费|安全|冷|热|下雨|好吃|拥挤|人多|贵|便宜|'
    r'远|近|允许|能进|能带|能用|可以用|可以带|可以刷|能刷|支持|接受|收|能拍照|可以拍照|有WiFi|有wifi|有信号).{0,6}吗|'
    r"^\s*(?:is|are|was|were|does|do|did|will|has|have)\b|\b(?:how much|how many|how long|how far|how do i|how can i|"
    r"how to|what time|when (?:does|do|is|are)|where (?:is|are|can i|do i)|what(?:'s| is| are)|which|why|is it|is there|"
    r'are there|do i need|does it|should i|can i (?:pay|use|bring|take photos|buy|get|enter|book|change money|withdraw|'
    r'charge|drink|find|take (?:a |the )?(?:plane|flight|train|bus|taxi|metro|subway)))\b',
    re.I)


def plain_fact_question(text):
    """True when the words are clearly a question about a fact and not a request about the plan (#2807)."""
    return (bool(_FACT_QUESTION.search(text)) and not _REQUEST.search(text) and not _PLAN_WORDS.search(text))


def planning_consult_enabled():
    """Server switch; off unless explicitly set to 1. Any other value fails the turn, as the other Lio 0/1 switches."""
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        raise ValueError('explicit planning consult switch value required')
    return value == '1'


def _current_sources(intake, current):
    if intake.city is not None and intake.city.get('source_index') == current:
        return True
    return any(type(ref) is dict and ref.get('source_index') == current
               for refs in intake.sources.values() for ref in refs)


def consult_in_planning(intake, text, *, current, planning, booking_unclear, held):
    """True when this planning-conversation turn is a question to answer, not a step of the plan."""
    if not planning or intake.intent != 'consult' or booking_unclear or held:
        return False
    if intake.planning_request_index == current or intake.publication_hold:
        return False
    if _current_sources(intake, current):
        return False
    if not plain_fact_question(text):
        return False
    return planning_consult_enabled()
