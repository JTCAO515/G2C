"""Explicit preference language supported by the synthetic Lio pilot."""
import re


_EN = r"(?:I (?:(?:usually|always|generally) )?(?:prefer|like|enjoy) |prefers? )?"
_ZH = r'(?:我(?:旅行时|旅游时)?(?:平时|通常|一般|一直)?(?:更)?(?:喜欢|偏爱|偏好|习惯|更爱))?'
_INTEREST_EN = r'(?:art|museums?|architecture|history|nature|scenic walks|food markets|local food)'
_INTEREST_ZH = r'(?:博物馆|美术馆|艺术|建筑|历史|自然风景|城市漫步|美食|菜市场)'
_REMEMBER = re.compile(r'^(?:(?:请(?:帮我)?)?记住[，、：:\s]*|(?:please )?remember(?: that)?[,:\s]+)', re.I)
_TRAVEL_QUALIFIER = re.compile(r' (?:when I travel|when travelling|when traveling)$', re.I)


def _forms(english, chinese, *, extra=''):
    forms = (_EN + '(?P<en>' + english + ')', _ZH + '(?P<zh>' + chinese + ')')
    return re.compile('|'.join((*forms, extra) if extra else forms), re.IGNORECASE)


_FORMS = {
    'travel.pace': _forms(
        r'(?:a )?(?:slow(?:er)?|fast(?:er)?|relaxed|leisurely) (?:travel pace|pace|trips?)|'
        r'(?:slow|fast)[- ]paced trips?|fewer stops (?:in|per) a? ?day|'
        r'no more than (?:one|two|three|[1-3]) sights a day',
        r'(?:慢节奏|快节奏)(?:(?:的)?(?:旅行|行程|旅游))?|(?:轻松|悠闲)(?:的)?(?:旅行|行程|旅游)|'
        r'每天(?:只|最多)(?:一|两|二|三|[1-3])个景点',
    ),
    'travel.budget': _forms(
        r'(?:budget[- ]friendly|moderate[- ]budget) trips?|'
        r'(?:a |an )?(?:luxury|luxurious|upscale) (?:trips?|travel(?: experiences?)?|vacations?|holidays?)|'
        r'(?:a )?budget (?:of )?(?:about |around |under )?[0-9]{1,5} (?:yuan|CNY|RMB|USD) (?:per|a) day',
        r'(?:经济实惠|中等预算|高预算|豪华|奢华|高端)(?:的)?(?:旅行|行程|旅游)(?:体验)?|'
        r'旅行预算(?:通常|一般)?(?:为|是)?每天[0-9]{1,5}元',
        extra=r'I usually budget [0-9]{1,5} (?:yuan|CNY|RMB|USD) (?:per|a) day',
    ),
    'lodging.style': _forms(
        r'(?:(?:staying|to stay) (?:at|in) )?(?:budget|boutique|central|quiet|upscale|luxury|luxurious|family-friendly) hotels?',
        r'(?:住)?(?:经济型|精品|市中心的|安静的|高档|豪华|奢华|家庭友好型)(?:的)?(?:酒店|住宿)',
    ),
    'travel.interests': _forms(
        _INTEREST_EN + r'(?: and ' + _INTEREST_EN + r')?',
        _INTEREST_ZH + r'(?:(?:和|、)' + _INTEREST_ZH + r')?',
    ),
    'diet.spicy': _forms(
        r'(?:mild|non[- ]spicy|spicy|not too spicy) food',
        r'(?:吃辣|不吃辣|少辣|微辣|口味清淡|清淡(?:的)?口味|辛辣(?:的)?食物)',
        extra=r"I (?:don't like|avoid) spicy food|no spicy food|我(?:平时|通常)?(?:不吃辣|吃辣)",
    ),
    'diet.taste': _forms(
        r'(?:sweet|savory|sour|salty) (?:food|flavo[u]?rs?)|(?:Cantonese|Sichuan|local) (?:food|cuisine)',
        r'(?:甜口|咸口|酸口|甜味|咸味|酸味|粤菜|川菜|当地菜|当地美食)',
    ),
    'quiet.entrance': _forms(
        r'(?:using )?(?:the )?quiet(?:er)? entrances?(?: (?:at|to) (?:parks|attractions|museums))?',
        r'(?:从|走|使用)?(?:比较)?安静的入口(?:进景点|进入景点)?',
    ),
}

# #2000 (M-2): health (allergy, illness, disability, mobility, pregnancy, medication) and religion (faith, halal /
# kosher / fasting, places of worship, "no pork" style diet rules) never become a memory candidate. The seven slots
# above are already ordinary tastes and habits; this is a second, independent gate over the WHOLE original turn and
# over the entry itself, so a sensitive word anywhere makes the turn yield nothing, whatever the model proposed.
# Allergies stay only in the phone-local show card. The match is deliberately broad: a missed preference costs one
# tap; a remembered diagnosis or faith costs trust. Travel-only words (a "temple" to visit) are not on the list.
_SENSITIVE = re.compile(
    r'过敏|敏感体质|哮喘|糖尿病|高血压|心脏病|癌|病史|疾病|生病|患有|患者|胃病|肠胃|肠炎|癫痫|抑郁|焦虑症|精神疾病|精神类|失眠|药|'
    r'怀孕|孕妇|孕期|哺乳|残疾|残障|行动不便|行动困难|腿脚不便|轮椅|拐杖|助行|视障|盲人|听障|耳聋|乳糖不耐|麸质|乳糜|'
    r'透析|手术|康复|医疗|医生|就医|诊断|低糖|无糖|忌口|'
    r'宗教|信仰|信教|教徒|穆斯林|回教|伊斯兰|清真|斋月|开斋|礼拜|祷告|祈祷|佛教|佛祖|拜佛|信佛|基督|天主|耶稣|教会|犹太|印度教|锡克|道教|'
    r'不吃猪|不吃牛|不吃荤|吃素|素食|斋戒|洁食|'
    r'(?:吃|守|持)斋|斋饭|斋期|视力|听力|晕车|晕船|近视|散光|\boperations?\b|recover(?:ing|y)|\blent\b|\bcane\b|(?<!fast )(?<!slow )(?<!avid )(?<!keen )(?<!johnnie )\bwalker\b|\bfasting\b|'
    r'有孕|孕在身|身体不好|身体不太好|腿(?:脚)?(?:不好|不便|疼|痛|有问题)|膝(?:盖)?(?:不好|疼|痛|有问题)|腰(?:不好|疼|痛|有问题)|关节|痛风|溃疡|高血糖|心脏|化疗|头疼|头痛|耳聋|聋哑|失聪|失明|全盲|盲童|无障碍|自闭|多动症|'
    r'念经|诵经|礼佛|佛门|拜拜(?!肉)|安息日|耆那|周五不吃肉|斋日|'
    r'chemo|arthritis|\bdeaf\b|\bblind\b(?! (?:tasting|date|box))|\bautis|\badhd\b|accessib(?!le (?:price|pric|cost|fare))|\bbad (?:back|knee|knees|leg|legs)\b|can.?t (?:climb|walk)|shabbat|\bjain\b|pescatarian|on fridays|\bkosher\b|'
    r'allerg|asthma|diabet|hypertension|blood pressure|heart (?:disease|condition)|cancer|chronic|disease|illness|medical|'
    r'medicat|medicine|prescription|\bpills?\b|diagnos|disabilit|disabled|wheelchair|mobility|walking (?:aid|stick)|crutch|'
    r'pregnan|nursing mother|breastfeed|depress|anxiety disorder|mental health|epilep|dialysis|surgery|injur|'
    r'gluten|celiac|lactose|intoleran|'
    r'\bulcers?\b|stomach (?:ache|pain|problem|trouble|issue|upset|hurts?|condition)|\bgastr(?!onom|opub)|\bibs\b|crohn|colitis|reflux|\bgout\b|'
    r'insomnia|sleep (?:apnea|problem|disorder|badly|issue)|can.?t sleep|cannot sleep|migraine|vertigo|\bdizz(?:y|iness)\b|nausea|\bnauseous\b|'
    r'hearing (?:loss|aid|impair)|vision (?:loss|impair)|poor eyesight|glaucoma|cataract|colou?r.?blind|'
    r'bipolar|schizophren|\bptsd\b|panic attack|eating disorder|osteopor|\bwalkers\b|rollator|'
    r'religio|faith|muslim|islam|halal|ramadan|fasting|prayer|\bpray|church|mosque|synagogue|buddhis|christian|'
    r'catholic|jewish|kosher|hindu|\bsikh|taoist|no pork|(?:don.?t|do not|never) eat (?:pork|beef)|vegetarian|vegan',
    re.IGNORECASE)


def sensitive(text):
    """True when text mentions health or religion (see above)."""
    return type(text) is not str or _SENSITIVE.search(text) is not None


PREFERENCE_SLOTS = frozenset(_FORMS)
_EXISTING_SLOTS = frozenset({'diet.spicy', 'quiet.entrance'})


def _value(form, text):
    text = _REMEMBER.sub('', text.strip()).rstrip('.。!！')
    text = _TRAVEL_QUALIFIER.sub('', text)
    match = form.fullmatch(text)
    if match is None:
        return None
    value = (match['en'] or match['zh'] or match[0]).casefold()
    if value.startswith(('慢节奏', '快节奏')):
        return value[:3]
    return value.removeprefix('a ')


def allows_pilot_preference_write(command):
    # #2038 (decided 2026-11-28, privacy first): every slot, the two older ones included, takes a write only when the
    # text is a supported statement of that slot (`_value`), and never when it is sensitive. Text that is not a health or
    # faith word but has nothing to do with the slot ("my stomach hurts" in diet.spicy) is not written: one missed
    # preference costs a tap, a wrong one costs trust.
    if sensitive(command.text):
        return False
    form = _FORMS.get(command.slot)
    if form is None or _value(form, command.text) is None:
        return False
    return command.slot in _EXISTING_SLOTS or command.kind == 'preference'


def explicit_pilot_preference(text, slots):
    """Resolve one complete statement within the newly approved pilot slots."""
    if sensitive(text):
        return None
    statement = _REMEMBER.sub('', text.strip())
    matches = [slot for slot in slots
               if slot in PREFERENCE_SLOTS - _EXISTING_SLOTS and _value(_FORMS[slot], statement) is not None]
    return (matches[0], statement) if len(matches) == 1 else None


def _statements(text):
    return [part.strip() for part in re.split(r'(?<=[.!。！])\s+|[。！]', text) if part.strip()]


def explicit_pilot_preferences(text, slots, *, max_entries):
    """Resolve a whole allowed statement or independent, fully supported statements."""
    single = explicit_pilot_preference(text, slots)
    if single is not None:
        return (single,)
    statements = _statements(text)
    if not statements or len(statements) > max_entries:
        return None
    found = []
    seen = set()
    for statement in statements:
        preference = explicit_pilot_preference(statement, slots)
        if preference is None or preference[0] in seen:
            return None
        seen.add(preference[0])
        found.append(preference)
    return tuple(found)


# #2065: a turn that mixes one preference with a request ("我不吃辣，帮我规划北京三天行程") used to yield nothing, because
# every statement had to be a preference. Such a turn now counts when one clause is a first-person statement of the
# slot (`_stated_value`) and no clause of the turn scopes, contrasts, quotes or reports it (`_QUALIFIER`). The forms
# and the sensitive gate are unchanged and still cover the whole turn; only the mixed-turn rule is new.
_CLAUSE = re.compile(r'((?:[^，,；;。！!？?\n.]|\.(?![\s]|$))+)((?:[，,；;。！!？?\n]|\.(?=\s|$)|\s)*)')
_QUESTION_END = re.compile(r'(?:吗|呢|么|嘛)\s*$')
# Words that make a mixed turn ambiguous about a lasting preference of the traveler: contrast, a one-off scope, quoting,
# translating or reporting, someone else, a denial. Matched in every clause that is not itself a stated preference (a
# stated clause fully matches a form, so its own words, such as "I don't like spicy food", are the form's); a hit
# means no mixed-turn candidate (the old whole-turn rule still applies). Erring wide only costs one missed "记住" button.
_QUALIFIER = re.compile(
    r'但是|但|不过|可是|然而|除了|除非|只是|而已|仅限|这次|这趟|这回|本次|今天|今晚|明天|暂时|临时|偶尔|有时|'
    r'翻译|译成|转述|引用|原话|他说|她说|他们说|别人|朋友|同事|老婆|老公|太太|丈夫|妻子|爸|妈|父母|孩子|家人|'
    r'不是|并不|其实不|没有说|以前|过去|曾经|不再|假如|如果|要是|万一|["“”‘’「」『』]|'
    r'(?<![A-Za-z])(?:but|however|though|although|except|unless|only|just|this (?:trip|time)|for now|today|tonight|'
    r'tomorrow|sometimes|occasionally|translate[sd]?|translation|quote[sd]?|says?|said|told|friends?|wife|husband|'
    r'partner|parents?|kids?|children|family|colleagues?|(?:is|are|am|was|were|do|does|did)(?:n.?t| not)|not|never|no longer|'
    r'anymore|used to|if|instead)(?![A-Za-z])',
    re.IGNORECASE)


def _stated_value(form, clause):
    """The slot value of a first-person statement clause ("我不吃辣", "I prefer luxury hotels"), else None.

    A bare value ("豪华酒店", "museums") is a statement only when it is the whole turn (the old rule); inside a mixed
    turn it may be a question's topic ("豪华酒店，三晚多少钱"), so it never counts here."""
    text = clause.strip()
    remembered = _REMEMBER.match(text) is not None
    text = _TRAVEL_QUALIFIER.sub('', _REMEMBER.sub('', text).rstrip('.。!！'))
    match = form.fullmatch(text)
    if match is None:
        return None
    group = 'en' if match['en'] is not None else 'zh' if match['zh'] is not None else None
    # An `extra` alternative is a whole first-person sentence, and so is "旅行预算…每天N元" (the traveler's own budget);
    # otherwise the prefix before the value must say it.
    stated = group is None or match.start(group) > 0 or remembered or match[group].startswith('旅行预算')
    if not stated:
        return None
    return _value(form, clause)


def _mixed_values(form, original):
    """Values of the slot stated in a mixed turn, or None when the turn has no usable stated clause.

    A qualifier in any other clause, or a stated clause that is asked as a question, voids the whole turn."""
    values = set()
    for clause, end in _CLAUSE.findall(original):
        if not clause.strip():
            continue
        value = _stated_value(form, clause)
        if value is None:
            if _QUALIFIER.search(clause):
                return None
            continue
        if '?' in end or '？' in end or _QUESTION_END.search(clause):
            return None
        values.add(value)
    return values or None


def supported_preference(entry, original):
    """Accept only a supported value stated in the original turn (whole-turn rule or mixed-turn rule, #2065)."""
    # Relaxing this rule (or `_FORMS` / `_statements` / `_value`) must change `lio_memory_gate` in the same PR: the
    # extraction gate skips a turn only because no form can match anywhere in it (`test_lio_memory_gate.Writable`).
    if sensitive(original) or sensitive(entry.text) or any(sensitive(evidence.quote) for evidence in entry.evidence):
        return False
    form = _FORMS.get(entry.slot)
    if entry.kind != 'preference' or form is None:
        return False
    value = _value(form, entry.text)
    if value is None or any(_value(form, evidence.quote) != value for evidence in entry.evidence):
        return False
    statements = _statements(original)
    values = {_value(form, statement) for statement in statements} - {None}
    if (values == {value}
            and all(any(_value(allowed, statement) is not None for allowed in _FORMS.values())
                    for statement in statements)):
        return True
    # #2065 mixed turn: every stated value of this slot agrees with the entry (its quotes were checked above).
    return _mixed_values(form, original) == {value}
