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
- the words do not ask for, continue or edit the plan (行程/计划/安排/第二天/改成/itinerary/day 2/swap ...).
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
    if _PLAN_WORDS.search(text):
        return False
    return planning_consult_enabled()
