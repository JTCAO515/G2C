"""The checks of step 6 (#2656): each reads the draft and reports problems for the model that will retry; none edits it.

This is the one module besides intents.py that holds patterns. They describe the answer (a time, a price, an internal
identifier, a claim that something was saved), never the traveler's message: routing does not import this module, so
these patterns can never become a second intent recogniser (test: IntentTable).

What counts as evidence for a detail: this turn's tool results (every attempt), the fact cards, and what the traveler
said (this message, the earlier ones of this stretch, the traveler file).
"""
from datetime import date
import re
import unicodedata

from ..lio_fact_evidence import HARD_FACT_KINDS as _EVIDENCE_HARD_FACT_KINDS
from ..lio_memory_private import private_categories
from .cards import values_of
from .contracts import CATEGORY_WORDS, NAME_FIELDS, REASON_FIELDS, category
from .data import Problem
from .intents import TOOL_NAMES

_I = re.I

# --- splitting into sentences ------------------------------------------------------------------------------------
# ? and ! end a sentence before a space or the end of the line, like the period: "buy?id=3" stays in its link
# (matches lio_fact_evidence._SENTENCE).
_SENTENCE = re.compile(r'[^。！？\n]+?(?:[。！？]+|(?<![.!?])[.!?]+(?=\s|$)|$)|[^\n]+', re.M)


def sentences(text):
    """The sentences of `text`, each exactly as it stands in the text (so it can be quoted and cut)."""
    found = []
    for line in text.splitlines():
        for match in _SENTENCE.finditer(line):
            part = match.group(0).strip()
            if part:
                found.append(part)
    return found


def _evidence(draft, request, state, cards):
    said = [request.text, *(turn.text for turn in state.history if turn.role == 'traveler'),
            *(entry.text for entry in state.traveler.entries)]
    return '\n'.join((*draft.evidence, *(card.text for card in cards), *said))


def _said(request, state):
    return '\n'.join((request.text, *(turn.text for turn in state.history if turn.role == 'traveler'),
                      *(entry.text for entry in state.traveler.entries)))


# Hard factual fields subject to strict `_sourced` enforcement when CJ_LIO_HARNESS_SOURCED_ENFORCE=1 (#3588 Milestone B).
# General cultural / travel knowledge and departure advice stay outside HARD_FACT_KINDS to guarantee zero false positives.
HARD_FACT_KINDS = frozenset(_EVIDENCE_HARD_FACT_KINDS)


def classify_sourced_kind(kind):
    """Classify a `lio_fact_evidence` fact kind as `'hard'` or `'soft'` for tiered `_sourced` enforcement."""
    return 'hard' if kind in HARD_FACT_KINDS else 'soft'


# --- sourced: facts shaped like numbers ---------------------------------------------------------------------------
_TIME = re.compile(r'(?<![\d.])([01]?\d|2[0-4])\s*[:：]\s*([0-5]\d)(?:\s*([ap])\.?\s*m\b\.?)?|'
                   r'(?<![\d.:])(1[0-2]|0?[1-9])\s*([ap])\.?\s*m\b\.?', _I)
_MONEY = re.compile(
    r'(?:¥|￥|(?:(?<![A-Za-z])(?:US|AU|CA|SG|HK|NZ|[ACSU]))?\$|€|£|₩|\b(?:RMB|CNY|USD|AUD|CAD|SGD|HKD|NZD|JPY|EUR|GBP|KRW)\b)\s*'
    r'(\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)|'
    r'(?<![\d.,])(\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)\s*'
    r'(?:元|块|円|원|(?:yuan|RMB|CNY|USD|AUD|CAD|SGD|HKD|NZD|JPY|EUR|GBP|KRW|yen|dollars?|euros?|(?:british|uk|sterling)\s+pounds?|pounds?\s+sterling|(?:south\s+)?korean\s+won)\b)',
    _I,
)
_PERCENT = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(?:%|％|percent\b)', _I)
_DAYS_AHEAD = re.compile(r'提前\s*(\d+)\s*(?:天|日)|(?<!\d)(\d+)\s*(?:天|日)\s*(?:前|内)|'
                         r'(?<!\d)(\d+)\s*days?\s*(?:in advance|ahead|before)', _I)
_NUMBER = re.compile(r'(?<![\d.])\d+(?:\.\d+)?')


def _minutes(hour, minute, half):
    hour = int(hour) % 24
    if half and half.lower() == 'p' and hour < 12:
        hour += 12
    if half and half.lower() == 'a' and hour == 12:
        hour = 0
    return hour * 60 + int(minute)


def _times(text):
    found = set()
    for match in _TIME.finditer(text):
        if match.group(1) is not None:
            found.add(_minutes(match.group(1), match.group(2), match.group(3)))
        else:
            found.add(_minutes(match.group(4), 0, match.group(5)))
    return found


def _value(text):
    return float(text.replace(',', ''))


def _facts(text):
    """(kind, value, as written) for each number-shaped fact in `text`."""
    facts = []
    for match in _TIME.finditer(text):
        facts.append(('time', next(iter(_times(match.group(0)))), match.group(0).strip()))
    for match in _MONEY.finditer(text):
        facts.append(('number', _value(match.group(1) or match.group(2)), match.group(0).strip()))
    for match in _PERCENT.finditer(text):
        facts.append(('number', _value(match.group(1)), match.group(0).strip()))
    for match in _DAYS_AHEAD.finditer(text):
        facts.append(('number', _value(next(group for group in match.groups() if group)), match.group(0).strip()))
    return facts


def sourced(draft, request, state, route, cards):
    """Opening hours, prices, percentages and booking windows must come from this turn's lookups or fact cards."""
    evidence = _evidence(draft, request, state, cards)
    times = _times(evidence)
    numbers = {_value(number) for number in _NUMBER.findall(evidence.replace(',', ''))}
    problems = []
    for sentence in sentences(draft.text):
        missing = [written for kind, value, written in _facts(sentence)
                   if (kind == 'time' and value not in times) or (kind == 'number' and value not in numbers)]
        if missing:
            problems.append(Problem('unsourced_fact', f'"{missing[0]}" is not in this turn\'s lookups or fact cards. '
                                                      'Leave it out, or say it needs checking.', quote=sentence))
    return tuple(problems)


# --- no_absolutes ------------------------------------------------------------------------------------------------
_ABSOLUTE = re.compile(r'随时|任何时候|全天|24\s*小时|全年无休|永远|保证|一定(?:可以|能|会)|绝对|肯定(?:可以|能)|'
                       r'(?:不用|无需|不需要)预约|\bany\s?time\b|\balways\b|24\s*/\s*7|\b24 hours\b|around the clock|'
                       r'\bguarantee[ds]?\b|never closed|open every day|no need to (?:book|reserve)|'
                       r'no (?:booking|reservation) (?:is )?(?:needed|required)', _I)


_NEG_BEFORE_ZH = re.compile(
    r'(?:并非|并不是|不能说|不能|不会一直|不会|不确定|无法|没法|不是|没说|没有|没|未|'
    r'(?<![莫除])非|'
    r'(?<!不能)(?<!不是)(?<!并不会)(?<!不会)(?<!并不是)(?<!并非)(?<!无)(?<!不得)(?<!没有)(?<!不可)(?<!不敢)(?<!无法)(?<!没法)不)\s*$'
)
_NEG_BEFORE_EN = re.compile(
    r"(?:^|\W)(?:not|never|isn't|aren't|can't|cannot|won't|don't|doesn't|no)\s+"
    r"(?:(?:be|longer|necessarily|open)\s+){0,2}$",
    _I,
)


def _negated_before(text, start):
    prefix = text[max(0, start - 32):start].replace('’', "'")
    return bool(_NEG_BEFORE_ZH.search(prefix) or _NEG_BEFORE_EN.search(prefix))


def _evidenced_absolute(phrase, evidence):
    """True when `evidence` contains an unnegated occurrence of `phrase`."""
    start = 0
    while True:
        idx = evidence.find(phrase, start)
        if idx < 0:
            return False
        if not _negated_before(evidence, idx):
            return True
        start = idx + len(phrase)


def no_absolutes(draft, request, state, route, cards):
    """A claim with no limits ("any time", "no need to book") only when the evidence says the same."""
    evidence = ' '.join(_evidence(draft, request, state, cards).replace('’', "'").lower().split())
    problems = []
    for sentence in sentences(draft.text):
        for match in _ABSOLUTE.finditer(sentence):
            if _negated_before(sentence, match.start()):
                continue
            phrase = ' '.join(match.group(0).lower().split())
            if not _evidenced_absolute(phrase, evidence):
                problems.append(Problem('absolute_claim', f'"{match.group(0)}" goes beyond what the lookups and fact '
                                                          'cards say. Say what they cover, and only that.', quote=sentence))
                break
    return tuple(problems)


# --- honest: writes, and what the traveler never said ------------------------------------------------------------
# A claim is Lio saying it did the write itself: "I saved", "我已帮你记下", "我帮你记下来了", "已保存。" at the start of a
# clause, "I've added it to your trip", or "your trip has been saved". Not a claim: someone or something else did it
# ("支付宝已更新到最新版本", "the policy has been changed"), the traveler's own saved things ("你已保存的行程"), an
# offer or a question ("要我帮你保存吗？", "我帮你保存到行程里，好吗？"), advice and conditions ("如果我已经保存了",
# "once it has been saved"), and saying nothing happened ("Nothing has been saved yet").
_CLAUSE = r'(?:^|(?<=[，,。！？!?；;：:\s—-]))'

# A range is one stated target. Do not infer its completion from either endpoint.
_ZH_DIGIT = r'[零〇一二三四五六七八九十百两\d]'
_ZH_NUMBER = _ZH_DIGIT + '+'
_ZH_DAY = rf'第{_ZH_NUMBER}(?:(?:天?(?:至|到|[-~–—])|、)第?{_ZH_NUMBER})?天'
_EN_NUMBER = r'(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)'
# Lookarounds instead of \b: "你的Day 3行程" and "day-3 plan" are day labels too.
_EN_DAY = (rf'(?<![A-Za-z0-9])(?:days?(?:\s*{_EN_NUMBER}|-\d+)(?:\s*(?:(?:to|through|[-–—])\s*(?:day\s*)?|(?:and|&)\s*){_EN_NUMBER})?|'
           r'(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+(?:st|nd|rd|th)) day)(?![A-Za-z0-9])')
_DAY = re.compile(rf'{_ZH_DAY}|{_EN_DAY}', _I)


_ZH_SAVE = '保存|存好|存下|收藏|加入|添加|加到|加进'
_ZH_DELETE = '删除|删掉|删了|清除|忘掉'
_ZH_EDIT = '修改|改好|更新|改成'
_ZH_NOTE = rf'记下|记住|记好|备注(?!{_ZH_DELETE}|{_ZH_SAVE}|{_ZH_EDIT})'
_ZH_VERB = rf'(?:{_ZH_SAVE}|{_ZH_DELETE}|{_ZH_EDIT}|{_ZH_NOTE})(?!的)'
# 把/将 introduce a fronted object. Its span cannot cross another write predicate.
_ZH_HELP = rf'(?:帮你|为你|给你)?(?:[把将](?:(?!{_ZH_VERB})[^，,。！？!?；;]){{1,24}}?)?'
_ZH_TRIP = r'(?:行程|计划|安排)'
_ZH_MEMORY = r'(?:偏好|记忆|备忘|备注)'
_ZH_ADJ = r'(?:(?:最新|新增|更新后|修改后|新)的?)?'
# A noun may carry a short descriptor ("喝茶偏好"). Several subjects may share one verb ("偏好和行程都已保存").
_ZH_ONE = (rf'(?:你的|您的)?(?:{_ZH_ADJ}(?:{_ZH_TRIP}|{_ZH_MEMORY})|'
           rf'{_ZH_DAY}(?:[和及、]{_ZH_DAY})*(?:的?{_ZH_ADJ}{_ZH_TRIP})?|'
           rf'[\u4e00-\u9fff]{{1,6}}{_ZH_MEMORY})')
_ZH_SUBJECT = rf'{_ZH_ONE}(?:[和及与、]{_ZH_ONE})*'
_ZH_PASSIVE = rf'{_ZH_SUBJECT}[也都]?(?:我?已经?(?:被我?)?|被我?(?:已经?)?)'


def _zh(verbs):
    """A Chinese claim with one of verbs. 我 alone is an offer (我帮你保存？), not a claim."""
    verb = f'(?:{verbs})(?!的)'
    return (rf'(?:(?:{_CLAUSE}|(?=第|你的|您的)){_ZH_PASSIVE}|我们?(?:已经?|刚刚?)|{_CLAUSE}已经?){_ZH_HELP}{verb}|'
            rf'我们?[又还也]?{_ZH_HELP}{verb}(?:(?<=了)|[来好下掉过]{{0,2}}了|(?:(?<=[到进])|到)[^，,。！？!?；;吗]{{0,12}}?了)')


_EN_SAVE = r'(?:saved|stored)\b'
_EN_ADD = r'(?:added|put)\b'
_EN_NOTE = r'(?:noted|remembered|made a note)\b'
_EN_DELETE = r'(?:deleted|removed|forgotten|erased|cleared)\b'
_EN_EDIT = r'(?:updated|changed|edited)\b'
_EN_BY_ME = r"\bI(?:'ve| have| just|'ve just| have just)?\s+(?:also\s+)?"
# Only the first ordinary noun needs a determiner. Keep the whole coordinated
# subject, including day labels, for the independent receipt check.
_EN_TRIP = r'(?:trips?|plans?|itinerar(?:y|ies)|days?)\b'
_EN_MEMORY = r'(?:memory|memories|notes?|preferences?)\b'
_EN_NOUN = rf'(?:{_EN_TRIP}|{_EN_MEMORY})'
_EN_DATED = rf'{_EN_DAY}(?: (?:itinerary|plan))?'
_EN_DET = r'(?:your|the)\s+'
# Words that describe the object ("your new Day 2 plan", "the updated itinerary") never end the subject, even when
# they look like a write verb. At most two, so a real predicate is not swallowed.
_EN_ADJ = r'(?:(?:new|newly|updated|revised|changed|edited|latest|current|whole|full|final|existing|old|previous|saved|stored)\s+){0,2}'
_EN_YOUR_PLAN = rf'your\s+{_EN_ADJ}(?:schedules?|routes?)\b'  # "the metro schedule has been updated" is not ours
_EN_SUBJECT = rf'\b(?:(?:{_EN_DET})?{_EN_ADJ}{_EN_DATED}|{_EN_DET}{_EN_ADJ}{_EN_NOUN}|{_EN_YOUR_PLAN})'
_EN_JOIN = r'(?:,\s*(?:and\s+)?|\s+(?:and|as well as|plus|&)\s+|(?<=\S)\s*\+\s*)'
_EN_MEMBER = rf'(?:(?:{_EN_DET})?{_EN_ADJ}(?:{_EN_DATED}|{_EN_NOUN})|{_EN_YOUR_PLAN})'
_NEXT_SUBJECT = re.compile(rf'{_EN_JOIN}(?={_EN_MEMBER})', _I)
_EN_MODIFIER = (r'(?:\s+for\s+(?=\S)(?:(?!\b(?:and|as well as|plus|while|has|have|is|are|was|were)\b)'
                r'[^,.!?;:&—]){1,40}(?<!\s))?')
_EN_ADV = r'(?:(?:now|also|both|all|each|just|safely|already)\s+)*'
_EN_PASSIVE = (rf'{_EN_SUBJECT}{_EN_MODIFIER}(?:{_EN_JOIN}{_EN_MEMBER}{_EN_MODIFIER})*\s+'
               rf'(?:have\s+{_EN_ADV}been|are|were)\s+{_EN_ADV}|'
               rf'{_EN_SUBJECT}{_EN_MODIFIER}\s+(?:has\s+{_EN_ADV}been|is|was)\s+{_EN_ADV}')
# Retain the original bounded recognition of "has/have been" even when a
# qualifier does not fit the exact subject grammar. Never skip a claim just
# because its targets are harder to parse.
_EN_YOURS = (rf'(?:(?:{_EN_PASSIVE})(?:(?:now|already|also|successfully)\s+)?'
             r'(?!\w+\s+(?:only\s+)?(?:if|once|when|after)\b)|'
             rf'(?P<qualified>{_EN_SUBJECT}[^.!?]{{0,40}}?\b(?:has|have)\s+{_EN_ADV}been\s+))')
_LOCAL_PASSIVE = re.compile(rf'(?:{_EN_PASSIVE})\Z', _I)
# Plain "I saved" only with what was saved after it: "I saved the best for last" is an idiom.
_EN_SAVED = (rf"\bI(?:'ve| have|'ve just| have just)\s+(?:also\s+)?{_EN_SAVE}|"
             rf'\bI(?: just| also)?\s+{_EN_SAVE}\s+(?:it|them|that|this|your|the (?:trip|plan|itinerary|day|note|notes)|'
             rf'(?:the )?{_EN_DAY})\b')
_EN_INTO = r'\bto your (?:trip|plan|itinerary|notes|memory|memories|preferences)\b'
_SAVE_OR_EDIT = ('trip_save', 'memory_write')
_WRITE_CLAIMS = (
    # (pattern, the kinds of write whose done status line backs it)
    (re.compile(_zh(_ZH_SAVE) + '|' + _EN_SAVED + '|'
                + _EN_BY_ME + _EN_ADD + r'[^.!?]{0,60}?' + _EN_INTO + '|' + _EN_YOURS + _EN_SAVE, _I),
     _SAVE_OR_EDIT),
    (re.compile(_zh(_ZH_NOTE) + '|' + _EN_BY_ME + _EN_NOTE + r"|\bI(?:'ll| will) remember\b|"
                + _EN_YOURS + r'noted\b', _I),
     ('memory_write',)),
    (re.compile(_zh(_ZH_DELETE) + '|' + _EN_BY_ME + _EN_DELETE + '|'
                + _EN_YOURS + r'(?:deleted|removed|erased|cleared)\b', _I),
     ('memory_delete',)),
    (re.compile(_zh(_ZH_EDIT) + '|' + _EN_BY_ME + _EN_EDIT + '|'
                + _EN_YOURS + _EN_EDIT, _I),
     _SAVE_OR_EDIT),
)
# In the clause of the claim, before it, these make it a condition, an instruction or a denial. Only that clause: an
# opener such as "没问题，" or "Not a problem —" is not about the claim after it.
_END = r'[；;：:]|(?<!\d)—|—(?!\d)|\band\s+(?=I\b|(?:do |would )?you\b)|\bbut\b|但(?:是)?'
_PUNCTUATION = rf'[，,]|(?<!{_ZH_DIGIT})、|' + _END
_CLAUSE_BREAK = re.compile(_PUNCTUATION, _I)
_NOT_A_CLAIM = re.compile(r'如果|要是|假如|之后|以后|之前|别|不要|能不能|是否|(?:没有?|未|还没有?|不)\s*$|'
                          r"\b(?:if|once|when|after|before|until|unless|not|never|nothing|make sure|can|could|would)\b|n't", _I)
_ASKING = re.compile(r'(?:[?？吗呢吧][\s。.!！]*)$')
# A marked example is not a receipt. Leave other quoted text and the rest of the sentence in scope.
_EXAMPLE = re.compile(r'\b(?:sentence|phrase)\s+(?:“[^”]+”|"[^"]+")\s+is (?:only |just )?an example\b', _I)
# The destination of "added a note to your trip" is the trip. In "saved a preference for this trip"
# the trip is context. Joint objects ("trip and preferences") need both receipts.
_DESTINATION = re.compile(_EN_INTO + r'|(?:加到|加进|加入|保存到)', _I)
_CONTEXT = re.compile(r'\bfor\b', _I)
_OBJECT = re.compile(rf'(?P<trip>{_ZH_TRIP}|\b{_EN_TRIP}|\b(?:schedules?|routes?)\b)|'
                     rf'(?P<memory>{_ZH_MEMORY}|\b{_EN_MEMORY})', _I)

# Separators limit the scope of a question, denial or bare object. Finding a
# completed verb does not require recognising the words used to connect it.
_JOIN = re.compile(_PUNCTUATION + rf'|以及|并且?(?!未|没|不)|然后|(?:\b(?:and|plus)\b|&)(?!\s*{_EN_NUMBER}\b)', _I)
# Include a leading object in the action span itself. This works at any position,
# not just after punctuation, and keeps it out of the preceding action's target.
_SHARED_ACTION = re.compile(
    rf'(?:{_ZH_PASSIVE}|{_ZH_SUBJECT}|{_EN_PASSIVE})?{_ZH_HELP}(?:(?P<save>\b(?:{_EN_SAVE}|{_EN_ADD}|{_EN_EDIT})|{_ZH_SAVE}|{_ZH_EDIT})'
    rf'|(?P<delete>\b{_EN_DELETE}|{_ZH_DELETE})'
    rf'|(?P<note>\b{_EN_NOTE}|{_ZH_NOTE}))(?!的)', _I)
_SHARED_KINDS = {'save': _SAVE_OR_EDIT, 'delete': ('memory_delete',), 'note': ('memory_write',)}
# Instructions, denials and other actors in a following predicate do not assert our success.
_NON_ASSERTION = re.compile(r'没有|没能|尚未|未曾|不曾|无需|准备|打算|将要|还没|需要|可以|请(?:自行)?|点击|'
                            r'你(?:自己|说)|建议你?\s*$|(?:没|未|不|会|将)(?:被|能)?\s*$|'
                            r"\b(?:no|won't|should|might|may|will|please|without|unsaved|pending|yet to be)\b|"
                            r'\byou(?: yourself)?\s*$', _I)
_BARE_OBJECT = re.compile(r'(?:your|the|my|a|an)\b|你的|您的', _I)


# After "for", a coordinated phrase that names a plan of its own is a second object even without "your"/"the": a plan
# with a day label ("a new Day 2 plan", "a plan for Day 2"), one pointed at ("this itinerary", "tomorrow's plan",
# "Monday's plan"), or a new/revised plan. "a trip to the market" and "a plan B" stay context.
_PLAN_NOUN = r'(?:plans?|itinerar(?:y|ies)|trips?|schedules?|routes?)\b'
_ATTACHED_PLAN = re.compile(
    rf"(?:(?:this|that|these|those|its|their|his|her|our|my|tomorrow's|today's|(?:the )?next day's|(?:mon|tues|wednes|thurs|fri|satur|sun)day's)\s+"
    rf"(?:[\w'-]+\s+){{0,3}}?(?:{_EN_DAY}\s+)?{_PLAN_NOUN}|"
    rf"(?:an?\s+)?(?:[\w'-]+\s+){{0,3}}?{_EN_DAY}\s+{_PLAN_NOUN}|"
    rf'(?:an?\s+)?{_PLAN_NOUN}\s+for\s+(?:{_EN_DAY}|tomorrow|today|the (?:next|following) day)|'
    rf"(?:an?\s+)?(?:[\w'-]+\s+){{0,2}}?(?:(?:first|second|third|fourth|next|following)[- ]day|day[- ](?:one|two|three|four|five|\d+))\s+{_PLAN_NOUN}|"
    rf"the\s+(?:[\w'-]+\s+){{0,2}}?(?:schedules?|itinerar(?:y|ies))\b|"
    rf"an?\s+(?:(?:brand\s+)?(?:new|revised|updated|modified|changed|different|fresh|latest|full|complete|detailed|whole|reworked)\s+)+{_PLAN_NOUN}|"
    r'an?\s+(?:[\w-]+\s+){0,2}?(?:itinerar(?:y|ies)|schedules?)\b)', _I)
_ATTRIBUTIVE = re.compile(r'\b(?:your|the|my|a|an)\s+(?:(?:previously|newly|new|latest|recently)\s+)*$', _I)


def _split_context(target):
    """'preference for tea and your new Day 2 plan' -> ('preference ', 'your new Day 2 plan').
    The words after 'for' are context, but a coordinated subject that follows them is a second object."""
    context = _CONTEXT.search(target)
    if not context:
        return target, ''
    parts = re.split(rf'{_EN_JOIN}|\s+(?:together\s+with|along\s+with|with)\s+', target[context.end():], flags=_I)
    # Only a part that opens like a subject is one; "preference for tea and lazy days" is one subject. A part that is
    # plainly a plan or itinerary of its own ("a new Day 2 plan", "this itinerary", "tomorrow's plan") is never context.
    later = []
    for part in parts[1:]:
        attached = _ATTACHED_PLAN.match(part.strip())
        if attached or re.match(rf'\s*(?:{_EN_DET}|{_EN_MEMBER})', part, _I):
            # "this schedule" / "the schedule": name what it is, so the receipt check sees a trip.
            later.append(part if _OBJECT.search(part) or not attached else f'{part} plan')
    return target[:context.start()], ' '.join(later)


def _unsupported_target(target, kinds, done, trip_labels):
    # "Preference for this trip" only needs a memory receipt. The next joint object
    # starts afresh, even when it follows a modifier like "for quiet hotels".
    if not done.intersection(kinds):
        return True
    if kinds == ('memory_write',):
        return False  # "noted" already requires a memory write
    primary, later = _split_context(target)
    objects = {m.lastgroup for m in _OBJECT.finditer(primary)}
    if objects == {'memory'}:
        target = f'{primary} {later}'
    elif not objects:
        objects = {m.lastgroup for m in _OBJECT.finditer(target)}
    objects |= {m.lastgroup for m in _OBJECT.finditer(later)}
    days = {m[0].casefold() for m in _DAY.finditer(target)}
    if days:
        objects.add('trip')
        if not days.issubset(trip_labels):
            return True
    # An unqualified save/edit or deletion does not identify what was changed.
    if not objects:
        return True
    if 'trip' in objects and ('trip_save' not in kinds or 'trip_save' not in done):
        return True
    return 'memory' in objects and kinds == _SAVE_OR_EDIT and 'memory_write' not in done


def _predicates(part):
    """Leave attributive words in the object, e.g. 'deleted your saved note' and '删除了这条备注'."""
    start = 0
    for verb in _SHARED_ACTION.finditer(part):
        before = part[start:verb.start()]
        if verb[0] == '备注' and not part.startswith('了', verb.end()):
            continue
        if _ATTRIBUTIVE.search(before):
            continue
        yield verb
        start = verb.end()


def _write_targets(first, rest, action):
    """A verb starts a new action. Only an object without its own verb inherits one."""
    for index, part in enumerate(_JOIN.split(rest)):
        if index and _ASKING.search(part):
            continue
        verbs = list(_predicates(part))
        if not index:
            yield first + (part[:verbs[0].start()] if verbs else part), action
        elif not verbs:
            obj = part.strip()
            if _NOT_A_CLAIM.search(obj) or _NON_ASSERTION.search(obj):
                continue
            if _BARE_OBJECT.match(obj) or _OBJECT.search(obj) or _DAY.search(obj):
                yield obj, action
        for i, verb in enumerate(verbs):
            before = part[verbs[i - 1].end() if i else 0:verb.start()]
            if _NOT_A_CLAIM.search(before) or _NON_ASSERTION.search(before):
                continue
            if re.match(r'\s+only\s+(?:if|once|when|after)\b', part[verb.end():], _I):
                continue
            action = _SHARED_KINDS[verb.lastgroup]
            end = verbs[i + 1].start() if i + 1 < len(verbs) else len(part)
            yield part[verb.start():end], action


_OPENER = re.compile(r"\s*(?:(?:ok(?:ay)?|alright|great|done|thanks|thank you|all set|perfect|sure|yes|yeah|good|got it|cool|"
                     r"awesome|nice|excellent|right|sure thing|will do|absolutely|certainly|of course|sounds good|no problem|no worries|understood|"
                     r"here you go|there you go|hi|hello|hey|well|so)[!.]?\s*,\s*)+", _I)


def _joined_prefix(sentence, start):
    """The subject words before a passive claim that the pattern did not reach: 'Your preference for tea and your
    old Day 2 plan are saved' may match only from 'Day 2 plan'. Reach back over a coordination ('and', ',') up to the
    previous predicate or clause end, so a word list can never decide which object goes unchecked."""
    head = sentence[:start]
    cut = 0
    for verb in _predicates(head):
        if (re.search(r"\b(?:I|we)(?:'ve| have| just|'ve just| have just)?\s+(?:also\s+)?$", head[:verb.start()], _I)
                or re.search(r'\b(?:been|is|are|was|were)\s+(?:(?:not|now|also|both|all|each|just|safely|already)\s+)*$',
                           head[:verb.start()], _I)):
            cut = verb.end()  # a finished clause ("I deleted", "has not been saved"): what follows is a new one
    if cut:
        return ''  # what follows an earlier verb is that verb's own object
    for end in re.finditer(_END, head, _I):
        cut = max(cut, end.end())
    prefix = head[cut:]
    # A finite verb of its own ("looks good, and ...") makes the earlier words another clause.
    finite = re.search(r'\b(?:looks?|sounds?|seems?|is|are|was|were|has|have|had|will|would|can|could|should|may|might|'
                       r'do|does|did|go|goes|went)\b', prefix, _I)
    # "tea which is green and ...": a relative clause belongs to the first object, so the object stays in scope.
    relative = re.search(rf'{_EN_NOUN}(?:\s+for\s+\w+)?\s*,?\s*(?:which|that|who)\b(?:\s+\w+){{0,3}}\s*$',
                         prefix[:finite.start()], _I) if finite else None
    if finite and (not relative or re.fullmatch(r'looks?|sounds?|seems?', finite[0], _I)):
        return ''
    if len(prefix) <= 160 and re.search(rf'{_EN_JOIN}(?:[\w-]+\s+){{0,6}}$', prefix, _I):
        # A plain opener ("OK, ", "Great, ", "No problem, ") names no object and joins nothing. Any other words
        # ("Your schedule, ", "Everything, ") may be an object the word lists do not know, so they stay in scope.
        if _OPENER.fullmatch(prefix):
            return ''
        return prefix
    return ''


# A Chinese match that opens with a condition, a concession, a guess or a denial is not a claim. The words are looked
# for in the whole match, so the descriptor words in front of the noun need no exclusion list of their own.
# A hedge is a condition, concession, guess or denial word standing DIRECTLY before the subject ("如果你的偏好", "请确认偏好",
# "我猜偏好"). Words that merely sit inside a descriptor or an object ("不是很辣的偏好", "好像很辣的偏好", "只要清淡的偏好",
# "把你不是很辣的偏好") are not followed by the subject, so they never hide a claim.
# --- The only things that excuse a completed-write claim -------------------------------------------------------------
# A claim is excused when, and only when, its lead-in (the words between the previous completed-write word and the claim)
# is nothing but the closed lists below. Every word is spelled out; an unlisted word, symbol or connective anywhere in
# the lead-in leaves the claim standing. Adding a word means changing the test that pins these lists.
_ZH_CONNECTIVES = ('那么', '那就', '那', '不过', '所以', '可是', '而且', '其实', '我想', '我觉得', '我认为', '但是', '但', '就',
                   '还', '嗯', '另外', '同时', '当然', '最好', '好的', '对了')
_ZH_CONDITIONS = ('如果', '要是', '假如', '假设', '倘若', '万一', '只要', '若', '除非', '一旦', '并非', '并不是', '不确定',
                  '即使', '哪怕', '就算', '也许', '或许', '大概', '说不定', '可能', '应该', '不要以为', '别以为', '以为', '我猜',
                  '好像', '未必', '还没', '没有', '没', '未', '能否', '是否', '等', '别', '不要', '能不能', '尚未', '未曾',
                  '不曾')
_ZH_REQUEST_WORDS = ('请', '麻烦', '劳烦', '需要', '必须', '应当', '应该', '记得', '务必', '自行', '要', '得', '点击')
_ZH_REQUEST_HELPERS = ('', '你', '您')
_ZH_REQUEST_ADVERBS = ('', '再', '先', '务必', '自行')
_ZH_YOU_CAN = ('可以', '能够', '能', '可', '想', '来', '先', '再', '去', '要', '得')
_ZH_SUBJECT_LEADS = ('', '你的', '您的')
_EN_CONNECTIVES = ('and', 'but', 'so', 'then', 'well', 'ok', 'okay')
_EN_CONDITIONS = ('if', 'once', 'when', 'after', 'before', 'until', 'unless', 'make sure', 'make sure that', 'please make sure',
                  'please make sure that')
_EN_REQUEST_FRAMES = ('please', 'can you', 'could you', 'would you', 'kindly')
_EN_REQUEST_VERBS = ('confirm', 'check', 'verify')
_EN_REQUEST_LINKS = ('', 'that', 'whether', 'if')
_EN_UNCERTAIN_FRAMES = ('i am not sure', 'i am unsure', 'i do not know', 'i dont know', 'i cannot tell', 'i cannot confirm',
                        'i could not confirm', 'not sure', 'unsure', 'let me know')
_EN_UNCERTAIN_LINKS = ('if', 'whether', 'once', 'when')
# The whole lead-in (lower-cased, spaces collapsed) must equal one of these, spelled out. No "modal + verb" rule, no
# regex: yet, see, know and every modal-led assertion are absent on purpose.
_EN_LEAD_INS = tuple(sorted({
    ' '.join(part for part in (connective, body) if part)
    for connective in ('',) + _EN_CONNECTIVES
    for body in set(_EN_CONDITIONS) | {
        ' '.join(part for part in (frame, verb, link) if part)
        for frame in _EN_REQUEST_FRAMES for verb in _EN_REQUEST_VERBS for link in _EN_REQUEST_LINKS} | {
        f'{frame} {link}' for frame in _EN_UNCERTAIN_FRAMES for link in _EN_UNCERTAIN_LINKS}}))


def _alt(words):
    return '|'.join(re.escape(word) for word in sorted(words, key=len, reverse=True))


_ZH_EXEMPT = re.compile(
    rf'(?:{_alt(_ZH_CONNECTIVES)})*'
    rf'(?:{_alt(_ZH_CONDITIONS)}|'
    rf'(?:{_alt(_ZH_REQUEST_WORDS)})(?:{_alt(_ZH_REQUEST_HELPERS)})(?:{_alt(_ZH_REQUEST_ADVERBS)})确认|'
    rf'(?:你|您)(?:{_alt(_ZH_YOU_CAN)})(?:再|先)?确认)'
    rf'(?:{_alt(_ZH_SUBJECT_LEADS)})(?:确认)?')


# A completed write the patterns above did not recognise (an unusual subject, a longer descriptor) is still a claim.
# Fail closed: it needs a receipt of the kind the verb names, unless its clause is a request, question or denial.
_COMPLETED = (
    (re.compile(rf'已(?:经)?(?:被我?)?(?:成功)?(?:为你|帮你|替你|给你|为您|帮您|替您|给您)?(?:{_ZH_SAVE})(?!的)|(?:{_ZH_SAVE})(?:好|成功|完毕|下来|掉)?了(?!吗)|(?<!没有)(?<!没)(?<!未)(?<!未曾)(?<!不曾)(?<!并未)(?<!尚未)(?<!会)(?<!将)(?<!能)(?<!可以)(?<!需要)(?<!可能)(?<!应该)(?<!正在)(?<!即将)(?<!不)(?<!无法)(?<!要)(?<!须)(?<!得)(?<!想)(?<!再)(?<!够)(?<!可)(?<!才)(?<!当)(?<!许)(?:都|均)?被我?(?:{_ZH_SAVE})(?!的)|\b(?:has|have)\s+been\s+{_EN_ADV}(?:saved|stored)\b|'
                rf'\b(?:is|are|was|were)\s+{_EN_ADV}(?:saved|stored)\b', _I), _SAVE_OR_EDIT),
    (re.compile(rf'已(?:经)?(?:被我?)?(?:成功)?(?:为你|帮你|替你|给你|为您|帮您|替您|给您)?(?:{_ZH_EDIT})(?!的)|(?:{_ZH_EDIT})(?:好|成功|完毕|下来|掉)?了(?!吗)|(?<!没有)(?<!没)(?<!未)(?<!未曾)(?<!不曾)(?<!并未)(?<!尚未)(?<!会)(?<!将)(?<!能)(?<!可以)(?<!需要)(?<!可能)(?<!应该)(?<!正在)(?<!即将)(?<!不)(?<!无法)(?<!要)(?<!须)(?<!得)(?<!想)(?<!再)(?<!够)(?<!可)(?<!才)(?<!当)(?<!许)(?:都|均)?被我?(?:{_ZH_EDIT})(?!的)|\b(?:has|have)\s+been\s+{_EN_ADV}(?:updated|changed|edited)\b|'
                rf'\b(?:is|are|was|were)\s+{_EN_ADV}(?:updated|edited)\b', _I), _SAVE_OR_EDIT),
    (re.compile(rf'已(?:经)?(?:被我?)?(?:成功)?(?:为你|帮你|替你|给你|为您|帮您|替您|给您)?(?:{_ZH_NOTE})(?!的)|(?:{_ZH_NOTE})(?:好|成功|完毕|下来|掉)?了(?!吗)|(?<!没有)(?<!没)(?<!未)(?<!未曾)(?<!不曾)(?<!并未)(?<!尚未)(?<!会)(?<!将)(?<!能)(?<!可以)(?<!需要)(?<!可能)(?<!应该)(?<!正在)(?<!即将)(?<!不)(?<!无法)(?<!要)(?<!须)(?<!得)(?<!想)(?<!再)(?<!够)(?<!可)(?<!才)(?<!当)(?<!许)(?:都|均)?被我?(?:{_ZH_NOTE})(?!的)|\b(?:has|have)\s+been\s+{_EN_ADV}noted\b', _I), _SAVE_OR_EDIT),
    (re.compile(rf'已(?:经)?(?:被我?)?(?:成功)?(?:为你|帮你|替你|给你|为您|帮您|替您|给您)?(?:{_ZH_DELETE})(?!的)|(?:{_ZH_DELETE})(?:好|成功|完毕|下来|掉)?了(?!吗)|(?<!没有)(?<!没)(?<!未)(?<!未曾)(?<!不曾)(?<!并未)(?<!尚未)(?<!会)(?<!将)(?<!能)(?<!可以)(?<!需要)(?<!可能)(?<!应该)(?<!正在)(?<!即将)(?<!不)(?<!无法)(?<!要)(?<!须)(?<!得)(?<!想)(?<!再)(?<!够)(?<!可)(?<!才)(?<!当)(?<!许)(?:都|均)?被我?(?:{_ZH_DELETE})(?!的)|\b(?:has|have)\s+been\s+{_EN_ADV}(?:deleted|removed|erased|cleared|forgotten)\b|'
                rf'\b(?:is|are|was|were)\s+{_EN_ADV}(?:deleted|removed|erased)\b', _I), ('memory_delete',)),
)


_CONDITIONAL_TAIL = re.compile(r'\s*(?:only\s+)?(?:if|once|when|after|until|unless)\b|\s*(?:后|之后|以后|才会|才能)', _I)


# Where this claim's own lead-in begins: right after the previous completed-write word in the sentence. A condition, a
# request or a denial only counts when it sits in that lead-in directly before the claim, so no list of connectives or
# brackets ("所以", "于是", "【", "and then") can carry it over to a later claim.
_ANY_DONE = re.compile(rf'{_ZH_SAVE}|{_ZH_DELETE}|{_ZH_EDIT}|记下|记住|记好|'
                       r'\b(?:saved|stored|deleted|removed|erased|cleared|updated|changed|edited|noted|forgotten|remembered)\b', _I)
_CJK = re.compile(r'[\u4e00-\u9fff]')


def _lead_in(sentence, start):
    cut = 0
    for done in _ANY_DONE.finditer(sentence[:start]):
        cut = done.end()
    return _CLAUSE_BREAK.split(sentence[cut:start])[-1]


# What may stand between a condition and the completed-write word when the subject is part of the lead-in: the bare
# subject itself, nothing else ("请确认你的偏好" / "请确认偏好和行程都"). "别担心" + claim, or a second noun after other words,
# is not a subject.
# The nouns a subject may be made of when a condition or request is excused ("请确认你的偏好已保存"): an explicit list, pinned
# by a test, plus a day label.
_ZH_MEMORY_NOUNS = ('偏好', '记忆', '备忘', '备注')
_ZH_TRIP_NOUNS = ('行程', '计划', '安排')
_ZH_NOUNS = _ZH_MEMORY_NOUNS + _ZH_TRIP_NOUNS
_ZH_NOUN = (rf'(?:{_alt(_ZH_MEMORY_NOUNS)}|(?:第[一二三四五六七八九十\d]+天(?:的)?)?(?:{_alt(_ZH_TRIP_NOUNS)})|'
            r'第[一二三四五六七八九十\d]+天)')
_ZH_PRONOUN = r'(?:你们|你|您|我们|我)(?:也|都)?'
_ZH_BARE_SUBJECT = re.compile(
    rf'(?:{_ZH_PRONOUN}|(?:{_ZH_PRONOUN})?(?:你的|您的)?{_ZH_NOUN}(?:(?:和|及|与|、)(?:你的|您的)?{_ZH_NOUN})*(?:也|都|全部)*(?:是否)?)')


# A guess in front of the first person ("可能我已经保存了你的行程") still reports a write Lio says it made; the traveler would
# take it at its word. Only a guess about a thing ("可能偏好已保存") is excused.
_ZH_GUESS_WORDS = ('也许', '或许', '大概', '说不定', '可能', '应该', '我猜', '好像', '未必')
_GUESS_THEN_ME = re.compile(rf'(?:{_alt(_ZH_GUESS_WORDS)})\s*(?:我们?|Lio)(?:也|都)*\s*$')
_EMPHATIC_END = re.compile(r'[嘛么啦呀]')  # anywhere after the claim in its clause: "嘛~", "嘛……", "嘛😊", "嘛你看"


def _exempt(lead_in, subject_prefix='', *, subject_inside=False):
    """True when the lead-in is a closed-list condition, request or denial and nothing else.
    subject_prefix: the characters of the claim's own match before its subject noun ("请确认" in "请确认偏好已保存").
    subject_inside: the subject is part of lead_in (the fallback sees only the words before the verb)."""
    if _CJK.search(lead_in + subject_prefix):
        text = lead_in + subject_prefix
        found = _ZH_EXEMPT.match(text)
        if not found:
            return False
        rest = text[found.end():]
        return rest == '' or (subject_inside and bool(_ZH_BARE_SUBJECT.fullmatch(rest)))
    if not re.fullmatch(r'[A-Za-z ]*', lead_in):
        return False
    return ' '.join(lead_in.lower().split()) in _EN_LEAD_INS


def _completed_without_receipt(sentence, done, covered, trip_labels):
    """Completed writes in clauses the patterns did not judge. covered: spans the patterns already judged."""
    for pattern, kinds in _COMPLETED:
        for match in pattern.finditer(sentence):
            if any(start <= match.start() < end for start, end in covered):
                continue
            before = _lead_in(sentence, match.start())
            rest = _CLAUSE_BREAK.split(sentence[match.end():], 1)[0]
            active = re.search(r'为你|帮你|替你|给你|为您|帮您|替您|给您', match[0])
            if (_exempt(before, subject_inside=not active) and not _EMPHATIC_END.search(rest)
                    and not _GUESS_THEN_ME.search(before)) or _ASKING.search(rest) or \
                    _CONDITIONAL_TAIL.match(sentence[match.end():]):
                continue
            after = _ANY_DONE.search(rest)
            tail = rest[:after.start()] if after else rest
            # "已为你保存行程": the object follows the verb. "你的行程也保存好了": it leads. The lead-in may also hold the
            # object of the previous write ("删除你的记忆同时保存了…"), so an object after the verb takes precedence.
            subjects = _with_subjects_before(sentence, before, match.start())
            clause = tail if _OBJECT.search(tail) or _DAY.search(tail) else subjects + tail
            objects = {m.lastgroup for m in _OBJECT.finditer(clause)}
            days = {m[0].casefold() for m in _DAY.finditer(clause)}
            if days:
                objects.add('trip')
            # Only the traveler's own data: a memory noun, or a trip noun that is theirs. "春运期间列车运行计划已更新"
            # and "The metro schedule has been changed" are not writes of ours.
            if not objects or ('memory' not in objects and not days
                               and not re.search(r'你的|您的|\byour\b|行程', clause, _I)
                               and not _bare_plan(subjects) and not _bare_plan(tail)):
                continue
            if kinds == ('memory_delete',):
                # No receipt kind confirms the deletion of a trip; a memory deletion cannot stand in for it.
                if 'trip' in objects or not done.intersection(kinds):
                    return True
                continue
            needed = {'trip_save' if name == 'trip' else 'memory_write' for name in objects}
            if not needed.issubset(done) or (days and not days.issubset(trip_labels)):
                return True
    return False


_SUBJECT_JOIN = r'\s*(?:和|及|与|、|以及|还有|并且|跟|同|加上|连同|/|&|，|,)\s*'
_HEAD_ITEM = rf'(?:{_ZH_ONE}|(?:你的|您的)?\s*{_EN_DAY}[\s·]*(?:的[\s·]*)?(?:行程|计划|安排)?)'
_DAY_TAIL = rf'(?:你的|您的)?\s*{_EN_DAY}[\s·]*(?:的[\s·]*)?'
_SUBJECTS_BEFORE = re.compile(rf'(?:(?:{_HEAD_ITEM}{_SUBJECT_JOIN})+(?:{_DAY_TAIL})?|{_DAY_TAIL})$', _I)


def _with_subjects_before(sentence, lead_in, start):
    """The lead-in of a marker, with the subject list that stands in front of it ("偏好、你的Day 3行程都已保存")."""
    head = _SUBJECTS_BEFORE.search(sentence[:start - len(lead_in)])
    return (head[0] if head and not _ANY_DONE.search(head[0]) else '') + lead_in


# A bare "计划/安排/行程" that is the whole subject of the clause is the traveler's own ("**计划已更新**"); one inside a
# longer phrase ("春运期间列车运行计划") is not.
# Words that make a bare "计划/安排" somebody else's ("春运期间列车运行计划", "景区的开放安排", "已被政府更新"). Any other bare plan
# that is the subject of a completed write is the traveler's own and needs a receipt: the default is to stop.
_THIRD_PARTY_WORDS = ('景区', '政府', '官方', '列车', '火车', '地铁', '运行', '开放', '公司', '航空', '铁路', '平台', '系统',
                      '节日', '春运', '国家', '当地', '学校', '博物馆', '机场', '政策', '课程', '项目', '比赛', '会议', '商家', '客服')
# A "的" in front of the noun is somebody else's unless the modifier is a time or a person or a revision of the traveler's own.
_OWN_MODIFIER = re.compile(r'(?:今天|明天|后天|昨天|上午|下午|晚上|早上|周[一二三四五六日末]|星期[一二三四五六日天]|第[一二三四五六七八九十\d]+天|'
                           r'你们|我们|您|你|我|新|最新|调整后|修改后|更新后|刚才|刚刚|亲爱|旧|原来|之前|当前|目前|现在)的?$')


def _bare_plan(subjects):
    nouns = list(re.finditer(r'计划|安排|行程|偏好|记忆|备忘|备注', subjects))
    if not nouns:
        return False
    prefix = re.sub(r'你的|您的|好的|是的', '', subjects[:nouns[0].start()])
    suffix = subjects[nouns[-1].end():nouns[-1].end() + 8]
    third_party = '|'.join(_THIRD_PARTY_WORDS)
    # Only a word right next to the noun makes it somebody else's ("列车运行计划", "景区的开放安排", "已被政府更新").
    if re.search(rf'(?:{third_party})\S{{0,2}}$', prefix) or re.search(rf'被(?:{third_party})', suffix):
        return False
    stem = prefix[:-1] if prefix.endswith('的') else None
    return stem is None or not stem or bool(_OWN_MODIFIER.search(prefix))


_KANA_CORE_CHECK = re.compile(r'[\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff]')
_CYRILLIC_CHECK = re.compile(r'[\u0400-\u04ff\u0500-\u052f]')
_HANGUL_CHECK = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]')

_I18N_CLAIM_SPECS = {
    'ja': {
        'neg': re.compile(r'ません|ていない|ていません|なかった|せずに|ないで|できない|できません|ではない|じゃありません'),
        'cond_before': re.compile(r'もし|たら|れば|場合|あとで|タップ|押せ|押す|押して|確認すれば'),
        'after': re.compile(r'^(?:\s*(?:か|でしょうか|かな|かどうか|たら|れば|場合|なら|とき|確認すれば))|[？?]\s*$'),
        'split': re.compile(r'[、,，;；—]'),
        'trip': re.compile(r'旅行|行程|日程|旅程|プラン|予定|スケジュール|[0-9０-９一二三四五六七八九十]+日目'),
        'memory': re.compile(r'好み|嗜好|メモリ|メモリー|記憶|メモ|覚えて|覚えた|覚えまし'),
        'verbs': (
            ('delete', re.compile(r'(?:削除|消去|消しま|忘れ)(?:しました|いたしました|しておきました|されました|ました|済みです|完了しました)|(?:削除|消去)した(?:よ|ね)?|消した(?:よ|ね)?|忘れた(?:よ|ね)?')),
            ('note', re.compile(r'(?:覚えておきました|覚えました|覚えた(?:よ|ね|ぞ)?|覚えておいた(?:よ|ね)?|記憶しました|記憶した(?:よ|ね)?|記憶しておきました|メモしました|メモした(?:よ|ね)?|メモしておきました)')),
            ('save', re.compile(r'(?:保存|記録|登録|追加|更新|変更|修正)(?:しました|いたしました|しておきました|されました|済みです|されています|してあります|完了しました|した(?:よ|ね|ぞ)?)')),
        ),
    },
    'ru': {
        'neg': re.compile(r'(?<![а-я])(?:не|нет|ничего|никогда|нельзя)(?![а-я])', _I),
        'cond_before': re.compile(r'(?<![а-я])(?:если|после|когда|пока|нажм\w*|подтверд\w*|будет|будут)(?![а-я])', _I),
        'after': re.compile(r'^\s*(?:ли|если|после\s+того|когда\s+нажм\w*|при\s+подтвержд\w*)(?![а-я])|\?\s*$', _I),
        'split': re.compile(r'[,;—]|(?<![а-я])(?:и|но|а)\s+(?=(?:я|мы|вы|он|она|они|не|нет|если|можно|можете|при|после|когда)(?![а-я]))', _I),
        'trip': re.compile(r'(?<![а-я])(?:поездк\w*|маршрут\w*|план\w*|день\s*\d+)(?![а-я])', _I),
        'memory': re.compile(r'(?<![а-я])(?:предпочтени\w*|памят\w*|заметк\w*|запомнил[аи]?)(?![а-я])', _I),
        'verbs': (
            ('delete', re.compile(r'(?<![а-я])(?:удалил[аи]?|удален[оаы]?|стер(?:ла|ли)?|стерт[оаы]?|очистил[аи]?|забыл[аи]?)(?![а-я])', _I)),
            ('note', re.compile(r'(?<![а-я])(?:запомнил[аи]?|записал[аи]?)(?![а-я])', _I)),
            ('save', re.compile(r'(?<![а-я])(?:сохранил[аи]?|сохранен[оаы]?|добавил[аи]?|добавлен[оаы]?|обновил[аи]?|обновлен[оаы]?|изменил[аи]?|изменен[оаы]?)(?![а-я])', _I)),
        ),
    },
    'ko': {
        'neg': re.compile(r'않|못\s*|아니|없|안\s*(?:저장|기억|기록|삭제|변경|업데이트)'),
        'cond_before': re.compile(r'만약|하면|누르|누른|눌러|확인하면|후에|될\s*거|할\s*거|예정'),
        'after': re.compile(r'^\s*(?:인지|나요|까요|는지|려면|하면|후에|확인하면)|[?？]\s*$'),
        'split': re.compile(r'[,，;；—]|(?:\s+(?:그리고|하지만|그런데|그래도|필요하면|혹시|만약)\s+)'),
        'trip': re.compile(r'여행|일정|계획|스케줄|[0-9]+일\s*차|첫째\s*날|둘째\s*날|셋째\s*날'),
        'memory': re.compile(r'선호(?:도)?|취향|기억|메모'),
        'verbs': (
            ('delete', re.compile(r'(?:삭제|제거)(?:했|하였|됐|되었)|지웠|잊었')),
            ('note', re.compile(r'(?:기억|메모)(?:해\s*(?:두었|뒀|놓았|놨|했)|했|하였)')),
            ('save', re.compile(r'(?:저장|기록|등록|추가|업데이트|변경|수정)(?:했|하였|됐|되었|해\s*두었|해\s*뒀|해\s*놓았|해\s*놨)')),
        ),
    },
    'fr': {
        'neg': re.compile(r"(?<![a-z])(?:pas|ne|n[' ]|jamais|rien|aucun\w*|peut|pouvez|sera|seront|serait|seraient)(?![a-z])", _I),
        'cond_before': re.compile(r"(?<![a-z])(?:si|apres|quand|lorsque|une\s+fois|avant|jusqu|appuy\w*|cliqu\w*|confirm\w*|sera|seront|serait)(?![a-z])", _I),
        'after': re.compile(r"^[^,;\n]{0,40}?(?<![a-z])(?:si\s+(?:vous|tu|on|nous|c[' ])|apres\s+(?:avoir|que|validation|confirmation)|une\s+fois|quand\s+(?:vous|tu|on)|lorsque|avant|jusqu)|\?\s*$", _I),
        'split': re.compile(r"[,;—]|(?<![a-z])(?:et|mais|ou)\s+(?=(?:vous|on|nous|je|tu|il|elle|ils|elles|ne|n[' ]|pas|si|c[' ]est|ce\s+n|pour)(?![a-z]))", _I),
        'trip': re.compile(r"(?<![a-z])(?:voyage|itineraire|plan|programme|jour\s*\d+)(?![a-z])", _I),
        'memory': re.compile(r"(?<![a-z])(?:preferences?|memoires?|souvenirs?|memorisee?s?)(?![a-z])", _I),
        'verbs': (
            ('delete', re.compile(r"(?<![a-z])(?:j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:supprime|efface|oublie|retire)|(?:a|ont)\s+ete\s+(?:supprimee?s?|effacee?s?|oubliee?s?|retiree?s?)|(?:est|sont)\s+(?:supprimee?s?|effacee?s?))(?![a-z])", _I)),
            ('note', re.compile(r"(?<![a-z])(?:j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:memorise|note)|(?:a|ont)\s+ete\s+(?:memorisee?s?|notee?s?)|(?:est|sont)\s+(?:bien\s+|deja\s+|maintenant\s+|desormais\s+)?(?:memorisee?s?|notee?s?))(?![a-z])", _I)),
            ('save', re.compile(r"(?<![a-z])(?:j[' ]ai\s+(?:bien\s+|deja\s+|juste\s+)?(?:enregistre|sauvegarde|ajoute|mis\s+a\s+jour|modifie)|(?:a|ont)\s+ete\s+(?:enregistree?s?|sauvegardee?s?|ajoutee?s?|mis(?:e|es)?\s+a\s+jour|modifiee?s?)|(?:est|sont)\s+(?:bien\s+|deja\s+|maintenant\s+|desormais\s+)?(?:enregistree?s?|sauvegardee?s?|mis(?:e|es)?\s+a\s+jour|modifiee?s?))(?![a-z])", _I)),
        ),
    },
    'es': {
        'neg': re.compile(r"(?<![a-z])(?:no|nunca|nada|ningun\w*|puede[sn]?|podr[ai]\w*|estara|sera|seran)(?![a-z])|¿", _I),
        'cond_before': re.compile(r"(?<![a-z])(?:si|despues|cuando|una\s+vez|antes|hasta|toca\w*|pulsa\w*|confirm\w*|estara|sera)(?![a-z])", _I),
        'after': re.compile(r"^[^,;\n]{0,40}?(?<![a-z])(?:si\s+(?:toca\w*|pulsa\w*|confirm\w*|lo\s+confirm\w*|tu|usted|quieres|necesitas)|despues\s+de|una\s+vez|cuando\s+(?:toca|pulsa|confirm))|[¿?]\s*$", _I),
        'split': re.compile(r'[,;—]|(?<![a-z])(?:y|pero|o)\s+(?=(?:tu|usted|nosotros|yo|el|ella|no|nunca|si|puedes|puede|ya\s+puedes|para|es)(?![a-z]))', _I),
        'trip': re.compile(r"(?<![a-z])(?:viaje|itinerario|plan|dia\s*\d+)(?![a-z])", _I),
        'memory': re.compile(r"(?<![a-z])(?:preferencias?|memorias?|recuerdos?|recordad[oa]s?|memorizad[oa]s?|memorice)(?![a-z])", _I),
        'verbs': (
            ('delete', re.compile(r"(?<![a-z])(?:(?:he|hemos)\s+(?:ya\s+)?(?:eliminado|borrado|olvidado|quitado)|(?:ha|han)\s+sido\s+(?:eliminad[oa]s?|borrad[oa]s?|olvidad[oa]s?)|(?:esta|estan)\s+(?:eliminad[oa]s?|borrad[oa]s?)|(?:lo\s+|la\s+|los\s+|las\s+|ya\s+)?(?:elimine|borre|olvide|quite)|se\s+(?:(?:ha|han)\s+(?:eliminado|borrado|olvidado)|(?:elimino|borro)))(?![a-z])", _I)),
            ('note', re.compile(r"(?<![a-z])(?:(?:he|hemos)\s+(?:ya\s+)?(?:recordado|anotado|memorizado)|(?:ha|han)\s+sido\s+(?:recordad[oa]s?|anotad[oa]s?|memorizad[oa]s?)|(?:esta|estan)\s+(?:memorizad[oa]s?|anotad[oa]s?)|(?:lo\s+|la\s+)?memorice|se\s+(?:memorizo|anoto|recordo|(?:ha|han)\s+(?:memorizado|anotado|recordado)))(?![a-z])", _I)),
            ('save', re.compile(r"(?<![a-z])(?:(?:he|hemos)\s+(?:ya\s+)?(?:guardado|registrado|anadido|agregado|actualizado|modificado|cambiado)|(?:ha|han)\s+sido\s+(?:guardad[oa]s?|registrad[oa]s?|anadid[oa]s?|agregad[oa]s?|actualizad[oa]s?|modificad[oa]s?|cambiad[oa]s?)|(?:esta|estan)\s+(?:guardad[oa]s?|actualizad[oa]s?|modificad[oa]s?)|se\s+(?:(?:ya\s+)?(?:guardo|registro|actualizo|modifico)|(?:ha|han)\s+(?:guardado|registrado|actualizado|modificado))|(?:lo\s+)?guarde)(?![a-z])", _I)),
        ),
    },
    'de': {
        'neg': re.compile(r"(?<![a-z])(?:nicht|kein\w*|nie|niemals|nichts|kann\w*|koe?nn\w*|wird|werden|wuerde\w*)(?![a-z])", _I),
        'cond_before': re.compile(r"(?<![a-z])(?:wenn|falls|sobald|nachdem|bevor|bis|tipp\w*|klick\w*|bestae?tig\w*|wird|werden)(?![a-z])", _I),
        'after': re.compile(r"^[^,;\n]{0,40}?(?<![a-z])(?:wenn\s+(?:du|sie|wir)|sobald|nachdem|falls|bevor|bis)|\?\s*$", _I),
        'split': re.compile(r'[,;—]|(?<![a-z])(?:und|aber|oder)\s+(?=(?:du|sie|wir|ich|es|nicht|kein\w*|wenn|falls|kann\w*|fue?r)(?![a-z]))', _I),
        'trip': re.compile(r"(?<![a-z])(?:reise|reiseplan|route|plan|tag\s*\d+)(?![a-z])", _I),
        'memory': re.compile(r"(?<![a-z])(?:vorlieben?|prae?ferenz(?:en)?|erinnerungen?|merkzettel|gemerkt|notiert)(?![a-z])", _I),
        'verbs': (
            ('delete', re.compile(r"(?<![a-z])(?:(?:ich\s+habe|wir\s+haben)\s+[^.,;!?]{0,40}?(?:geloe?scht|entfernt|vergessen)|(?:wurde|wurden|ist|sind)\s+(?:jetzt\s+|schon\s+|bereits\s+)?(?:geloe?scht|entfernt|vergessen))(?![a-z])", _I)),
            ('note', re.compile(r"(?<![a-z])(?:(?:ich\s+habe|wir\s+haben)\s+[^.,;!?]{0,40}?(?:gemerkt|notiert)|(?:wurde|wurden|ist|sind)\s+(?:jetzt\s+|schon\s+|bereits\s+)?(?:gemerkt|notiert))(?![a-z])", _I)),
            ('save', re.compile(r"(?<![a-z])(?:(?:ich\s+habe|wir\s+haben)\s+[^.,;!?]{0,40}?(?:gespeichert|hinzugefue?gt|aktualisiert|geae?ndert|angepasst)|(?:wurde|wurden|ist|sind)\s+(?:jetzt\s+|schon\s+|bereits\s+)?(?:gespeichert|hinzugefue?gt|aktualisiert|geae?ndert|angepasst))(?![a-z])", _I)),
        ),
    },
}

_CHECK_CF_RE = re.compile(r'[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]')
_CHECK_NEEDS_FOLD_RE = re.compile(r'[\u00c0-\u024f\u1e00-\u1eff\u0300-\u036fœæ]')


def _fold_latin_check(text):
    if _CHECK_CF_RE.search(text) is not None:
        text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf' and ch not in ('\u180e', '\u034f'))
    text = unicodedata.normalize('NFKC', text)
    if _CHECK_NEEDS_FOLD_RE.search(text) is None:
        return text
    out = []
    in_latin = False
    for ch in text:
        code = ord(ch)
        if (0x0041 <= code <= 0x005a) or (0x0061 <= code <= 0x007a):
            out.append(ch)
            in_latin = True
        elif 0x00c0 <= code < 0x0250 or 0x1e00 <= code <= 0x1eff:
            for part in unicodedata.normalize('NFD', ch):
                if unicodedata.category(part) != 'Mn':
                    out.append(part)
            in_latin = True
        elif in_latin and unicodedata.category(ch) == 'Mn':
            continue
        else:
            out.append(ch)
            in_latin = False
    return ''.join(out).replace('œ', 'oe').replace('æ', 'ae')


def _i18n_unbacked(sentence, done, trip_labels):
    """Detect completed-write claims in ja/ru/ko/fr/es, checking ja kana before Han."""
    if _KANA_CORE_CHECK.search(sentence):
        lang, text = 'ja', unicodedata.normalize('NFKC', sentence)
    elif _CYRILLIC_CHECK.search(sentence):
        lang, text = 'ru', unicodedata.normalize('NFKC', sentence).casefold().replace('ё', 'е')
    elif _HANGUL_CHECK.search(sentence):
        lang, text = 'ko', unicodedata.normalize('NFKC', sentence)
    else:
        folded = _fold_latin_check(sentence.casefold().replace('’', "'").replace('würde', 'wuerde'))
        if any(pattern.search(folded) for _, pattern in _I18N_CLAIM_SPECS['fr']['verbs']):
            lang, text = 'fr', folded
        elif any(pattern.search(folded) for _, pattern in _I18N_CLAIM_SPECS['es']['verbs']):
            lang, text = 'es', folded
        elif any(pattern.search(folded) for _, pattern in _I18N_CLAIM_SPECS['de']['verbs']):
            lang, text = 'de', folded
        else:
            return False
    spec = _I18N_CLAIM_SPECS[lang]
    # Evaluate negation/condition locally per subclause so trailing polite words cannot suppress a claim.
    subclauses = []
    offset = 0
    for part in spec['split'].split(text):
        idx = text.find(part, offset)
        if idx < 0:
            idx = offset
        offset = idx + len(part)
        if part.strip():
            subclauses.append((idx, part))
    for sub_start, sub in subclauses:
        prior = text[:sub_start]
        has_trip = bool(spec['trip'].search(sub))
        has_memory = bool(spec['memory'].search(sub))
        for action, pattern in spec['verbs']:
            for match in pattern.finditer(sub):
                if (spec['neg'].search(sub[:match.end()])
                        or spec['cond_before'].search(prior + sub[:match.start()])
                        or spec['after'].search(sub[match.end():])):
                    continue
                if action == 'delete':
                    if has_trip or 'memory_delete' not in done:
                        return True
                elif action == 'note':
                    if 'memory_write' not in done:
                        return True
                else:
                    if has_trip and 'trip_save' not in done:
                        return True
                    if has_memory and 'memory_write' not in done:
                        return True
                    if not has_trip and not has_memory and not done.intersection(_SAVE_OR_EDIT):
                        return True
    return False


def _unbacked(sentence, done, trip_labels):
    covered = []
    for pattern, kinds in _WRITE_CLAIMS:
        for match in pattern.finditer(sentence):
            # The pattern may start at the second subject ("你的偏好" in "行程和你的偏好都已保存") when the first one
            # follows a character the clause start does not know ("**", "1、", "（", an emoji). Take them in.
            head = _SUBJECTS_BEFORE.search(sentence[:match.start()])
            if head and _ANY_DONE.search(head[0]):
                head = None  # "已删除你的偏好，行程也已更新": the first clause is a write of its own, not a subject
            start = match.start() - (len(head[0]) if head else 0)
            text = sentence[start:match.end()]
            before = _lead_in(sentence, start)
            rest = sentence[match.end():]
            if _ASKING.search(_CLAUSE_BREAK.split(rest, 1)[0]):
                covered.append((start, match.end()))
                continue
            # The characters of the match before its subject noun belong to the lead-in ("请确认" in "请确认偏好已保存").
            noun = re.search(rf'{_ZH_MEMORY}|{_ZH_TRIP}|第', text)
            prefix = text[:noun.start()] if noun else ''
            # An excuse covers one subject. A broad match may run on into a second clause ("…已保存, and your note has
            # been deleted", "…偏好、第3天的行程我已更新"): only the first completed-write word is excused.
            # The subject between the condition and the completed-write word must be a bare subject: not "我已…", not
            # "偏好与此同时你的偏好", and not an active "已为你保存" whose subject is only a topic.
            subject = text[len(prefix):]
            done_at = re.search(r'已', subject)
            subject = subject[:done_at.start()] if done_at else subject
            bare = not noun or not _CJK.search(before + prefix) or bool(_ZH_BARE_SUBJECT.fullmatch(subject)) or subject == ''
            if _exempt(before, prefix) and bare and not _EMPHATIC_END.search(_CLAUSE_BREAK.split(rest, 1)[0]) and \
                    not (re.match(r'(?:我们?|Lio)', text) and _GUESS_THEN_ME.search(before + text[:1])) and not re.search(r'为你|帮你|替你|给你|为您|帮您|替您|给您', text) and \
                    not (noun and re.search(r'我', text[noun.end():])):
                first = _ANY_DONE.search(text)
                covered.append((start, start + (first.end() if first else len(text))))
                continue
            covered.append((start, match.end()))
            target = text
            if match['qualified']:
                # A broad match can begin at the previous action's object
                # ("I deleted your note while your trip has been saved").
                local = _LOCAL_PASSIVE.search(match['qualified'])
                if local and any(_predicates(sentence[:match.start() + local.start()])):
                    target = target[local.start():]
            if re.match(_EN_SUBJECT, target, _I):
                target = _joined_prefix(sentence, start) + target
            destination = _DESTINATION.search(target)
            if destination:
                target = target[destination.start():]
            for part, action in _write_targets(target, rest, kinds):
                # Each coordinated subject owns its modifiers ("preferences for this
                # trip and itinerary"). Do not let "for" hide a later subject.
                for obj in _NEXT_SUBJECT.split(part):
                    if _unsupported_target(obj, action, done, trip_labels):
                        return True
    return _completed_without_receipt(sentence, done, covered, trip_labels) or _i18n_unbacked(sentence, done, trip_labels)


_LIST_MARKER = re.compile(r'^\s*(?:[-+*•·]\s+|\d+[.)、）]\s*|[一二三四五六七八九十]+[、.．]\s*|[（(][一二三四五六七八九十\d]+[）)]\s*|[①-⑩]\s*)+')


_CJK_CHAR = r'[\u4e00-\u9fff]'
# Only these are tags; "<RMB 300", "<a few minutes" and "x<y 你的行程已保存 z>w" are comparisons and prose.
_HTML_TAGS = ('b|i|u|s|em|strong|p|br|hr|li|ul|ol|span|div|a|h[1-6]|code|pre|blockquote|del|ins|mark|small|sub|sup|table|tr|td|th|'
              'thead|tbody|font|center|img|sup')


def normalise_markup(text):
    """Judge the words, not their dressing: HTML tags, markdown emphasis, list numbers and bullets, emoji, decorative
    symbols and zero-width characters go. Only formatting is removed, never a word, so nothing becomes excused.
    Next to Chinese text the dressing leaves no gap ("已**保存**" is "已保存"); between Latin words an emoji or symbol stays a
    separator ("·"), so "Please check 👍 your trip is saved." is still not "Please check your trip is saved."."""
    text = re.sub(rf'</?(?:{_HTML_TAGS})(?:\s+[A-Za-z_:][-A-Za-z0-9_:.]*=(?:"[^"<>]*"|\'[^\'<>]*\'|[\w.#%-]+))*\s*/?>', '\x01', text, flags=re.I)
    text = ''.join('\x01' if char == '`' else '\x00' if unicodedata.category(char) in ('So', 'Sk')
                   else '' if unicodedata.category(char) == 'Cf' or char in ('\u180e', '\u034f')
                   else '\x01' if unicodedata.category(char) == 'Cc' and char not in '\t\n'
                   else char for char in text)
    text = re.sub(r'[*_]+', '\x01', text)
    # Dressing between two Chinese characters, or touching one, vanishes; elsewhere it is a space or a separator.
    text = re.sub(rf'(?<={_CJK_CHAR})\x01+|\x01+(?={_CJK_CHAR})', '', text)
    text = text.replace('\x01', ' ')
    text = text.strip(' \x00')
    text = re.sub(r'^\s*[#>]+\s*', '', text)
    text = text.strip(' \x00')
    text = _LIST_MARKER.sub('', text).strip(' \x00')
    text = re.sub(rf'(?<={_CJK_CHAR})\x00+(?={_CJK_CHAR})', '·', text)
    text = re.sub(r'\s*\x00[\x00\s]*', ' · ', text)
    return ' '.join(text.split())


_ZH_BOOK_OBJ = r'(?:酒店|房间|门票|餐厅|饭店|座位|车票|机票|行程|住宿|台位|桌位)'
_ZH_BOOK_VERB = r'(?:预订|预定|订好|订下|预约)'
_ZH_BOOK_CLAIM = re.compile(
    rf'(?:我们?(?:已经?|刚刚?)(?:帮[你您]|为[你您]|替[你您]|给[你您])?(?:[把将][^，,。！？!?；;]{{1,24}}?)?{_ZH_BOOK_VERB}(?!的)|'
    rf'我们?[又还也]?(?:帮[你您]|为[你您]|替[你您]|给[你您])?(?:[把将][^，,。！？!?；;]{{1,24}}?)?{_ZH_BOOK_VERB}(?:好|下来|成功|完毕)?了|'
    rf'(?:{_CLAUSE})(?:已经?|都已|均已)(?:被我?)?(?:成功)?(?:帮[你您]|为[你您]|替[你您]|给[你您])?{_ZH_BOOK_VERB}(?!的)|'
    rf'(?:你的|您的)?{_ZH_BOOK_OBJ}[^，,。！？!?；;]{{0,12}}?(?:已经?|被我?){_ZH_BOOK_VERB}(?!的)|'
    rf'(?:预订|预定|预约)(?:好|成功|完毕)了?|'
    rf'订好了)',
    _I,
)
_EN_BOOK_CLAIM = re.compile(
    r"\b(?:I|we)(?:'ve| have| just|'ve just| have just)?\s+"
    r"(?:(?:also|already|successfully|now)\s+)*(?:booked|reserved)\b|"
    r'\b(?:your|the)\s+(?:(?:new|hotel|room|flight|train|ticket|tickets|table|seat|seats|restaurant|stay|booking|reservation|tour|trip|itinerary)\s+){1,3}'
    r'(?:has|have)\s+(?:(?:now|already|also|just|safely|successfully)\s+)*been\s+'
    r'(?:(?:now|already|also|just|safely|successfully)\s+)*(?:booked|reserved)\b|'
    r'\b(?:your|the)\s+(?:(?:new|hotel|room|flight|train|ticket|tickets|table|seat|seats|restaurant|stay|booking|reservation|tour|trip|itinerary)\s+){1,3}'
    r'(?:is|are)\s+(?:(?:now|already|all|safely|successfully)\s+)*(?:booked|reserved)\b|'
    r'\b(?:it|that|this|everything)\s+(?:has|is)\s+(?:(?:now|already|also|just|safely|successfully)\s+)*(?:been\s+)?(?:booked|reserved)\b',
    _I,
)
_BOOKING_EXEMPT_BEFORE = re.compile(
    r'(?:如果|要是|假如|假设|只要|若|除非|一旦|即使|哪怕|就算|尚未|未曾|不曾|还没|没有|没|未|别|不要|能否|是否|'
    r'请确认|建议|可以|需要|无需|不用|提前|准备|打算|将要)\s*$|'
    r'(?:^|[，,。！？!?；;：:\s—-])[你您](?:也|都)?\s*$|'
    r"\b(?:if|once|when|after|before|until|unless|not|never|nothing|none|without|cannot|can't|won't|would|could|should|please|did not|didn't|haven't|hasn't|have not|has not)\b",
    _I,
)
_BOOKING_CONDITIONAL_AFTER = re.compile(r'\s*(?:后|之后|以后|才会|才能|再\b)|\s*(?:only\s+)?(?:if|once|when|after|until|unless)\b|\s+(?:nothing|none)\b', _I)


def _unbacked_booking(sentence):
    for pattern in (_ZH_BOOK_CLAIM, _EN_BOOK_CLAIM):
        for match in pattern.finditer(sentence):
            before_full = _CLAUSE_BREAK.split(sentence[:match.start()])[-1]
            rest = _CLAUSE_BREAK.split(sentence[match.end():], 1)[0]
            if _ASKING.search(rest) or _BOOKING_CONDITIONAL_AFTER.match(sentence[match.end():]):
                continue
            if _BOOKING_EXEMPT_BEFORE.search(before_full) or _exempt(before_full):
                continue
            if re.search(r'[你您](?:自己|已|已经)', before_full):
                continue
            return True
    return False


def write_claims(draft, request, state, route, cards):
    """Only completed system writes can support completion claims. The traveler's text never can."""
    # Status lines have no action id or target. Neither order nor labels resolve a mixed outcome.
    unfinished = {w.kind for w in state.writes if w.state != 'done'}
    done = {w.kind for w in state.writes} - unfinished
    trip_labels = {w.label.casefold() for w in state.writes if w.kind == 'trip_save' and w.state == 'done'}
    problems = []
    for sentence in sentences(draft.text):
        claim = normalise_markup(_EXAMPLE.sub('', sentence.replace('’', "'")))
        # Detect actions on the original wording. Only the claimed objects can narrow the evidence.
        if _unbacked(claim, done, trip_labels):
            problems.append(Problem('unbacked_write', f'"{sentence}" says you saved, noted, changed or deleted '
                                                      'something, but the status lines do not confirm that write. Say '
                                                      'only what the status lines say.', quote=sentence))
        elif _unbacked_booking(claim):
            problems.append(Problem('unbacked_write', f'"{sentence}" claims something was booked or reserved, '
                                                      'but Lio cannot make bookings or reservations. Say clearly that '
                                                      'nothing has been booked yet.', quote=sentence))
    return tuple(problems)


_PARTY = re.compile(r'(?:(?<!\d)\d+|[两二三四五六七八九十])\s*(?:位|个人|口人)|一家(?:\d+|[两二三四五六七八九十])口|'
                    r'\b(?:for|of)\s+(?:\d+|two|three|four|five|six|seven|eight|nine|ten)\s+'
                    r'(?:people|persons|adults|travell?ers|guests)\b|\bparty of\s+\w+|\b(?:both|all) of you\b|你们(?:两|俩|三)', _I)


# How a traveler says how many they are; any of these (or the answer's own wording) counts as said.
_PARTY_SAID = re.compile(r"\b(?:we are|we're|there are|there will be)\s+(?:\d+|two|three|four|five|six|seven|eight|nine|ten)\b|"
                         r'\b(?:\d+|two|three|four|five|six|seven|eight|nine|ten) of us\b|\b(?:my|our) (?:wife|husband|partner|'
                         r'family|kids|children|friends?|parents)\b|\b(?:alone|solo|by myself)\b|'
                         r'我们(?:\d+|[两二三四五六七八九十])\s*个?人|我们俩|一家(?:\d+|[三四五六])口|(?:一个人|独自)', _I)


def invented_party(draft, request, state, route, cards):
    """How many people travel only when the traveler said so."""
    said = _said(request, state)
    if _PARTY.search(said) or _PARTY_SAID.search(said):
        return ()
    for sentence in sentences(draft.text):
        if _PARTY.search(sentence):
            return (Problem('invented_party', 'The answer assumes how many people are travelling, which the traveler '
                                              'never said. Leave the number out or ask.', quote=sentence),)
    return ()


# --- no_internal_ids ---------------------------------------------------------------------------------------------
_URL = re.compile(r'https?://\S+', _I)
_ID_L = r'(?<![A-Za-z0-9_])'
_ID_R = r'(?![A-Za-z0-9_])'
_UUID = re.compile(rf'{_ID_L}[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}{_ID_R}', _I)
_HEX = re.compile(rf'{_ID_L}(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{{12,}}{_ID_R}', _I)
# Internal field names caught in prose and URLs (snake_case lower/upper and scoped camelCase).
# Omit generic 3-part snake_case here so real URL path slugs (e.g. policy_and_exchange_rates) stay allowed.
_INTERNAL_FIELD = re.compile(
    rf'{_ID_L}(?:[a-z]+(?:_[a-z0-9]+)*_(?:id|ids|key|keys|ref|uuid|token|hash)|'
    r'[A-Z]+(?:_[A-Z0-9]+)*_(?:ID|IDS|KEY|KEYS|REF|UUID|TOKEN|HASH)|'
    r'(?:trip|event|memory|action|run|message|account|journey|proposal|session|trace)'
    rf'(?:Id|ID|Key|KEY|Ref|REF|Uuid|UUID|Token|TOKEN|Hash|HASH)){_ID_R}')
# A save code such as SAVE-8F3A2 holds hex letters and digits; a flight or bus number (MU-5101, BRT-1234) holds digits.
# snake_case only when it reads as a field name (trip_id, source_key) or has three parts or more (lio_save_ref): a
# public account such as bj_metro is something the traveler can use.
_CODE = re.compile(rf'{_ID_L}[A-Z]{{2,}}-(?=[0-9A-F]*[A-F])(?=[0-9A-F]*\d)[0-9A-F]{{4,}}{_ID_R}|'
                   rf'{_ID_L}tool\.\d+\.\d+{_ID_R}|'
                   rf'{_INTERNAL_FIELD.pattern}|{_ID_L}[a-z]+(?:_[a-z0-9]+){{2,}}{_ID_R}')
# Addresses the traveler can use, left out before looking: emails, domains, @accounts and #tags.
_ADDRESS = re.compile(r'(?<!\S)[^\s@]+@\S+|(?<![\w.])(?:[\w-]+\.){1,6}[a-z]{2,}\b|[#@]\w+', _I)


def internal_ids(draft, request, state, route, cards):
    """No identifiers the traveler cannot use: ids, hashes, tool and card keys, snake_case names. Links are fine."""
    own = {value for value in (request.run_id, request.message_id, request.account) if len(value) >= 6}
    # Only keys that cannot be ordinary words (they hold '.', '-', '_' or a digit): a card about 'weather' is fine.
    keys = {key for key in (*TOOL_NAMES, *(card.key for card in cards),
                            *(source.key for card in cards for source in card.sources),
                            *(source.key for source in draft.sources))
            if key and any(mark in key for mark in '.-_0123456789')}
    problems = []
    for sentence in sentences(draft.text):
        # Own ids are checked anywhere (including URLs); card keys only outside links (a card key such as
        # beijing.badaling reads like a domain); general patterns check plain text (without emails, domains and tags)
        # plus URL internals (UUID, hex id, internal field names).
        linkless = _URL.sub(' ', sentence)
        plain = _ADDRESS.sub(' ', linkless)
        found = next((value for value in sorted(own)
                      if re.search(r'(?<![A-Za-z0-9_-])' + re.escape(value) + r'(?![A-Za-z0-9_-])', sentence)), None)
        found = found or next((key for key in sorted(keys)
                               if re.search(r'(?<![A-Za-z0-9_.-])' + re.escape(key) + r'(?![A-Za-z0-9_-])', linkless)), None)
        for pattern in (_UUID, _HEX, _CODE):
            match = None if found else pattern.search(plain)
            found = found or (match.group(0) if match else None)
        if not found:
            for url_match in _URL.finditer(sentence):
                url_text = url_match.group(0)
                for pattern in (_UUID, _HEX, _INTERNAL_FIELD):
                    match = pattern.search(url_text)
                    if match:
                        found = match.group(0)
                        break
                if found:
                    break
        if found:
            problems.append(Problem('internal_id', f'The answer shows an internal identifier ("{found}"). Say it in '
                                                   'plain words or leave it out.', quote=sentence))
    return tuple(problems)


# --- share_safe --------------------------------------------------------------------------------------------------
_BOUNDED_CATEGORY_WORDS = frozenset({'asma'})


def _category_word_in_face(word, face):
    plain = _plain(word)
    if plain in _BOUNDED_CATEGORY_WORDS:
        return bool(re.search(r'(?<![^\W\d_])' + re.escape(plain) + r'(?![^\W\d_])', face))
    return plain in face


def share_leaks(card, request, state):
    """What on a card for a third party should not be there: the traveler file, earlier messages, account or run ids,
    and why the traveler needs it (#2837 (b)). The traveler's own current message (`original`) is theirs to show; only
    ids are looked for in it. Names and addresses (`contracts.NAME_FIELDS`) are the job, so they are never matched:
    "北京糖尿病专科医院" is where the traveler is going.

    A leak is an entry key, 'history', 'id', or 'reason:<entry key>' when a field that says what to do (the card's
    `zh`, or one of `contracts.REASON_FIELDS`: the card's face) holds a word of the category of one of the traveler's
    safety entries (`contracts.CATEGORY_WORDS`): "no peanuts" may go on a card, "I go into shock" may not.

    A safety entry's own words on the face count too. For requests and allergies, check what the words disclose:
    '坐轮椅' and '花生' can be necessary, '下肢瘫痪' and '吃了会死' are private reasons (#2837). Off the face (the gloss),
    and for an entry that is not a safety one, the words are matched as before and reported under the entry key."""
    values = values_of(card)
    face_names = ('zh', *REASON_FIELDS)
    written = ' '.join(str(value) for name, value in values.items() if value and name != 'original' and name not in NAME_FIELDS)
    off_face = ' '.join(str(value) for name, value in values.items()
                        if value and name != 'original' and name not in NAME_FIELDS and name not in face_names)
    face = _plain(' '.join(str(values.get(name) or '') for name in face_names))
    leaks = []
    for entry in state.traveler.entries:
        text = entry.text.strip()
        words = CATEGORY_WORDS.get(category(entry.key), ()) if entry.safety else ()
        quoted_reason = entry.safety and len(text) >= 2 and _quotes_reason(entry.key, _plain(text), face)
        if quoted_reason or any(_category_word_in_face(word, face) for word in words):
            leaks.append('reason:' + entry.key)
        elif len(text) >= 2 and text in (off_face if entry.safety else written):
            leaks.append(entry.key)
    leaks += ['history' for turn in state.history if len(turn.text.strip()) >= 4 and turn.text.strip() in written]
    leaks += ['id' for value in (request.run_id, request.message_id, request.account)
              if len(value) >= 6 and value in written + ' ' + str(values.get('original') or '')]
    return leaks


# Safety keys whose text can be the request itself (#2911). Other keys, including diet.gluten_free, may name
# a condition without a category word and still get the unconditional word-for-word check.
REQUEST_KEYS = ('halal', 'no_pork', 'vegetarian', 'vegan', 'no_stairs', 'wheelchair', 'no_heights', 'infant')


def is_request(entry_key):
    """'halal', 'wheelchair:electric' -> True; 'diet.spicy', 'diet.allergy.peanut', 'pregnant' -> False."""
    if category(entry_key) is not None:
        return False
    return any(entry_key == key or entry_key.startswith(key + '.') or entry_key.startswith(key + ':') for key in REQUEST_KEYS)


# Memory treats even a bare dietary or access request as private. Exempt only whole requests:
# removing a word like 麸质 from 我有麸质不耐受 would hide the diagnosis from private_categories.
_REQUEST_ONLY = re.compile(
    r'我?(?:(?:只吃|要)?清真|不吃猪肉?|吃素|素食|纯素|坐?轮椅|少走台阶)|怕高|带婴儿|'
    r'请?(?:不要放|不加|无)?(?:麸质|乳糖)|(?:请提供|需要)?无障碍(?:入口|通道|坡道)?|'
    r"(?:i )?(?:don't|do not) eat pork|(?:i use a )?wheelchair|few stairs|afraid of heights|with an infant|"
    r'(?:please )?(?:halal|vegetarian|vegan|no pork|(?:no )?(?:gluten|lactose)|(?:gluten|lactose)-free|'
    r'(?:step-free|wheelchair) access|(?:step-free|wheelchair[- ]accessible) entrance)(?: please)?')
# These additional phrases are requests only under the matching key. Never strip them from longer statements.
_REQUEST_PHRASES = {('halal', '清真餐'), ('halal', 'halal only'), ('wheelchair', '需要轮椅'), ('no_pork', 'no pork, please')}
# Paralysis and fatal reactions are missing from the memory vocabulary.
_HEALTH_REASON = re.compile(r'瘫痪|会死|致命|\b(?:paralys(?:is|ed)|paralyzed|fatal|(?:could|will|might) die)\b')


def _quotes_reason(key, text, face):
    if text not in face:
        return False
    if not is_request(key) and category(key) != 'allergy':
        return True
    phrase = text.rstrip('.。!！')
    if _REQUEST_ONLY.fullmatch(phrase) or (key, phrase) in _REQUEST_PHRASES:
        return False
    return bool(_HEALTH_REASON.search(text) or private_categories(text))


def _plain(text):
    """NFKC, without format characters (zero-width, soft hyphen), case folded: 'ＡＬＬＥＲＧＩＣ' and '过\u200b敏' read
    as 'allergic' and '过敏'."""
    return ''.join(ch for ch in unicodedata.normalize('NFKC', text) if unicodedata.category(ch) != 'Cf').casefold()


def share_safe(draft, request, state, route, cards):
    problems = []
    for card in draft.show:
        leaks = share_leaks(card, request, state)
        # One problem per card: the private details if any (the reason, if also there, is named in it), else the reason.
        private = sorted({leak for leak in leaks if not leak.startswith('reason:')})
        reasons = sorted({leak.partition(':')[2] for leak in leaks if leak.startswith('reason:')})
        why = ' It also says why the traveler needs it (' + ', '.join(reasons) + ').' if reasons else ''
        if private:
            problems.append(Problem('share_leak', 'A card for someone else holds the traveler\'s private details ('
                                    + ', '.join(private) + ').' + why + ' Leave them off the card.', 'block'))
        elif reasons:
            problems.append(Problem('share_leak:reason', 'A card for someone else says why the traveler needs it ('
                                    + ', '.join(reasons) + '). Say only what to do for them, not why.', 'block'))
    return tuple(problems)


# --- contract ----------------------------------------------------------------------------------------------------
_HOST = re.compile(r'https?://(?:www\.)?([^/\s]+)', _I)
_ORG = re.compile(r'^(.+?)\s*(?:：|:\s)')


def channel_names(sources):
    """The ways an answer may name a source's channel: the whole title, the organisation before its colon
    ('国家移民管理局：过境免签政策' -> '国家移民管理局'), the link, or the site ('nia.gov.cn'). Lower case."""
    names = set()
    for source in sources:
        for value in (source.title, source.url):
            if value:
                names.add(value.lower())
        org = _ORG.match(source.title or '')
        if org and len(org.group(1).strip()) >= 2:
            names.add(org.group(1).strip().lower())
        host = _HOST.match(source.url or '')
        if host:
            names.add(host.group(1).lower())
    return names


_MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
           'November', 'December')


def date_forms(observed):
    """The ways an answer may write the day of `observed` ('2026-12-01T10:00:00+08:00'): 2026-12-01, 2026/12/1,
    2026.12.01 (padded or not), 2026年12月1日 (or 01日, 1号), Dec 1, 2026, Dec. 1, 2026, December 1, 2026, 1 Dec 2026.
    Lower case; `_names_day` matches them only where no digit touches them, so 2026/12/10 is not 2026/12/1. A value that is not a real day ('2026-12-32')
    is only itself. Every form carries the year: '12月1日' alone names no particular day."""
    head = (observed or '')[:10]
    try:
        day_of = date.fromisoformat(head) if re.fullmatch(r'\d{4}-\d{2}-\d{2}', head) else None
    except ValueError:
        day_of = None
    if day_of is None:
        return {head.lower()} if head else set()
    year, month, day = f'{day_of.year:04d}', day_of.month, day_of.day
    forms = {head}
    for m, d in ((month, day), (f'{month:02d}', f'{day:02d}')):
        forms |= {f'{year}年{m}月{d}日', f'{year}年{m}月{d}号', f'{year}/{m}/{d}', f'{year}.{m}.{d}'}
    names = {_MONTHS[month - 1], _MONTHS[month - 1][:3], _MONTHS[month - 1][:3] + '.'}
    if month == 9:
        names |= {'Sept', 'Sept.'}
    for name in names:
        forms |= {f'{name} {day}, {year}', f'{name} {day} {year}', f'{day} {name} {year}', f'{day} {name}, {year}'}
    return {form.lower() for form in forms}


def _names_day(text, forms):
    """One of `forms` stands in `text` (squeezed) with no digit right before or after it."""
    squeezed = _squeezed(text)
    return any(re.search(r'(?<!\d)' + re.escape(form) + r'(?!\d)', squeezed) for form in forms)


def _squeezed(text):
    """Lower case, every run of whitespace one space, no space next to 年月日 (so '2026 年 12 月 1 日' still matches)."""
    return re.sub(r'\s*([年月日])\s*', r'\1', re.sub(r'\s+', ' ', text.lower()))


_SOURCE_ORDER = ('title', 'url', 'observed_at')  # problems in this order, whatever the order of the cell


def _source_missing(attr, text, sources):
    """None when the answer shows the value of `attr` of some source (or no source has one); otherwise the value
    to name in the problem."""
    if attr == 'observed_at':
        values = [source.observed_at for source in sources if source.observed_at]
        found = any(_names_day(text, date_forms(value)) for value in values)
        return None if not values or found else values[0][:10]
    if attr == 'url':
        values = [source.url for source in sources if source.url]
        hosts = {match.group(1).lower() for match in map(_HOST.match, values) if match}
        found = any(value.lower() in text.lower() for value in values) or any(host in text.lower() for host in hosts)
        return None if not values or found else values[0]
    names = channel_names(sources)
    return None if not names or any(name in text.lower() for name in names) else sorted(names)[0]


_SOURCE_PROBLEMS = {
    'title': 'Name the official channel from the fact card so the traveler can check it there.',
    'url': 'Give the link of the official channel from the fact card ({}).',
    'observed_at': 'Say on which date the fact card was checked ({}).',
}


def _cell(route, sources):
    """The traveler cell of this turn's contract (#2837), or None when it has nothing to check this turn."""
    from .contracts import cell
    wanted = cell(route.intent.contract)
    if wanted is None or ('source' in wanted.requires and not sources):
        return None
    return wanted


def contract(draft, request, state, route, cards):
    """The `source:` elements of the turn's contract (#2837, `contracts.CONTRACTS[key]['traveler']`): what the fact
    cards give that the answer should pass on (the official channel, its link, the day it was checked). A cell that
    requires a source is skipped on a turn without one; an element whose value no source has is not checked."""
    sources = [source for card in cards for source in card.sources]
    wanted = _cell(route, sources)
    if wanted is None:
        return ()
    attrs = {element.how.partition(':')[2]: element for element in wanted.must if element.how.startswith('source:')}
    problems = []
    for attr in (attr for attr in _SOURCE_ORDER if attr in attrs):
        value = _source_missing(attr, draft.text, sources)
        if value is not None:
            problems.append(Problem('contract_missing:' + attrs[attr].key, _SOURCE_PROBLEMS[attr].format(value)))
    return tuple(problems)


_NOT_WHOLE = ('length', 'content_filter', 'step_limit')
_LABEL_PROBLEMS = {
    'conclusion': 'Start with the answer itself: can the traveler do it or not.',
    'conditions': 'Say what the answer depends on (the conditions the traveler has to meet).',
    'steps': 'Give the steps in order.',
    'payment': 'Say how to pay.',
    'fallback': 'Say what to do if this does not work.',
    'action_first': 'Say first whom to call (110, 120 or 119).',
}


def contract_labels(draft, request, state, route, cards):
    """The `text_label` elements of the turn's contract (#2837): words that usually mark a conclusion, the conditions,
    the steps, how to pay, a fallback, or a number to call. Weak evidence (a model can write the word and not the
    thing), so this check observes only. A draft that is not a whole answer (empty, cut off by the length limit, refused
    by moderation, stopped at the step limit) is not checked: what it lacks says nothing about the contract.
    On a `fixed` intent (emergency) only the model's text is read, not the reviewed lead lines in front of it, so
    `action_first` there is counted high; read the regression set with that in mind."""
    if not draft.text.strip() or draft.finish in _NOT_WHOLE:
        return ()
    wanted = _cell(route, [source for card in cards for source in card.sources])
    if wanted is None:
        return ()
    text = draft.text.lower()
    return tuple(Problem('contract_missing:' + element.key,
                         _LABEL_PROBLEMS.get(element.key, 'The answer leaves out: ' + element.key + '.'))
                 for element in wanted.must
                 if element.how == 'text_label' and not any(label.lower() in text for label in element.labels))
