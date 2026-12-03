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
# every statement had to be a preference. Such a turn now counts only when it is built from a closed set of clause kinds
# (review b5a207ef: a blacklist of bad words let reported speech, "别记", translation and self-correction through):
#   - the preference: a first-person statement of the slot that begins with 我 or I (`_stated_value`); no bare value,
#     no subjectless "prefers …" / "no spicy food", no budget figure without 我;
#   - optionally, right before it, a lone "记住" / "remember" clause;
#   - other first-person statements of any slot (they must not conflict with this slot's value);
#   - plain requests (`_REQUEST_START` / `_REQUEST_ANY`: plan, recommend, how to get, what/where …) with none of
#     `_QUALIFIER` in them, and greetings or thanks on their own (`_SMALL_TALK`).
# Any other clause (他说, 比如, 别记, 用英文怎么说, 说错了, 对吧, 我是回民, 这一次预算有限 …) voids the mixed rule. The
# forms and the sensitive gate are unchanged and still cover the whole turn.
_CLAUSE = re.compile(r'((?:[^，,；;。！!？?\n.]|\.(?![\s]|$))+)((?:[，,；;。！!？?\n]|\.(?=\s|$)|\s)*)')
_QUESTION_END = re.compile(r'(?:吗|呢|么|嘛)\s*$')
_FIRST_PERSON = re.compile(r"(?:我(?!们)|I(?:'m|’m)?\s)", re.IGNORECASE)
_REMEMBER_ALONE = re.compile(r'(?:(?:请(?:帮我)?)?记住|(?:please )?remember(?: that)?)', re.IGNORECASE)
# A plain request clause: starts with a planning or asking verb, or (anywhere) carries a planning question word.
_REQUEST_START = re.compile(
    r'(?:(?:所以|那|那么|然后|另外|顺便)\s*)?(?:'
    r'(?:请|麻烦|能不能|能否|可以|可不可以)?\s*(?:帮我们?|帮忙|给我们?|替我们?)?\s*'
    r'(?:规划|安排|推荐|介绍|看看|看一下|找|查|排|设计|计划|做个(?:行程|计划|攻略))|'
    r'(?:我们?)?(?:想|打算|准备|计划|要)?(?:去|来|到)(?!了|不及)|(?:下(?:个)?(?:周|月|星期)|明天|后天|周末|月底|月初)|'
    r'(?:我们?)?(?:第一次|头一次)来|'
    r'(?:so |and |then )?(?:please |can you |could you |would you )?(?:plan|recommend|suggest|find|book|show me|arrange|'
    r'organi[sz]e|help (?:me |us )?(?:plan|find|choose|pick|book|arrange|organi[sz]e)|make (?:a |an |me a |us a )?'
    r'(?:plan|itinerary|schedule)|tell me (?:what|where|how))|what (?:should|can|could|to|are|is (?:good|there))|'
    r'where (?:should|can|to|is|are)|how (?:should|can I|do I get|to get|long|far|much|many)|'
    r'(?:i\'?m|we\'?re|i am|we are) (?:going|heading|visiting|travel)|(?:going|heading) to|(?:next|coming) (?:week|month)'
    r')', re.IGNORECASE)
_REQUEST_ANY = re.compile(
    r'有什么|有哪些|有啥|推荐|怎么(?:去|走|玩|安排|规划|逛)|吃什么|吃啥|几天|多少钱|多久|攻略|行程|路线|'
    r'(?:[0-9]+|[一二三四五六七八九十两]+)\s*[天日晚]|'
    r'(?<![A-Za-z])(?:plan|recommend\w*|suggest\w*|tips?|itinerary|what to|where to|how to get|any ideas|'
    r'[0-9]+ (?:days?|nights?))(?![A-Za-z])', re.IGNORECASE)
_SMALL_TALK = re.compile(r'(?:你好|您好|嗨|哈喽|谢谢|多谢|lio|hi|hello|hey|thanks|thank you)[啊呀呢哦~～]*', re.IGNORECASE)
# Words that must not appear in a request clause of a mixed turn: someone else, reporting, translating, writing or
# role-play, a memory instruction, a correction or joke, a tag question, a one-off scope, a hypothesis, or a health or
# faith errand (the preference itself is not sensitive, but the turn is not a plain trip request). Erring wide only
# costs one missed "记住" button; the old whole-turn rule still applies.
_QUALIFIER = re.compile(
    r'但是|但|不过|可是|然而|除了|除非|只是|而已|仅限|这次|这一次|这趟|这回|这一回|本次|此行|今天|今晚|暂时|临时|偶尔|有时|'
    r'翻译|译|转述|引用|原话|说|讲|写|读|念|英文|英语|日语|韩语|中文|普通话|'
    r'扮演|角色|练习|对话|这句|句子|自然|地道|回复|消息|草稿|改写|润色|'
    r'记|忘|别|不用|不要|算了|开玩笑|玩笑|说错|其实|对吧|是吧|对不对|是不是|你知道|'
    r'他|她|别人|朋友|闺蜜|对象|同事|室友|领导|老板|客户|老婆|老公|太太|丈夫|妻子|爸|妈|父母|孩子|儿子|女儿|家人|男友|女友|'
    r'不是|并不|没有|以前|过去|曾经|不再|假如|假设|比如|例如|如果|要是|万一|'
    r'医院|诊所|牙|伤|回民|回族|烧香|拜|辣|["“”‘’「」『』]|'
    r'(?<![A-Za-z])(?:but|however|though|although|except|unless|only|just|this (?:trip|time|one)|for now|today|tonight|'
    r'sometimes|occasionally|translat\w*|quote[sd]?|says?|saying|said|told|tell (?:the|them|him|her|my)|write|writing|'
    r'role\w*|persona|practi[cs]e|dialog\w*|draft|repl(?:y|ies)|message|sounds?|phrase|sentence|grammar|rewrite|polish|'
    r'kidding|joke|joking|actually|forget|remember|no need|right|correct|isn\'?t it|friends?|wife|husband|partner|'
    r'parents?|mom|mum|dad|son|daughter|boss|client|roommate|boyfriend|girlfriend|kids?|children|family|colleagues?|'
    r'he|she|they|his|her|their|not|never|no longer|anymore|used to|if|suppose|example|instead|'
    r'hospital|clinic|dentist|doctor|pharmacy|spic\w*)(?![A-Za-z])',
    re.IGNORECASE)


def _request(clause):
    text = clause.strip()
    return ((_REQUEST_START.match(text) is not None or _REQUEST_ANY.search(text) is not None)
            and _QUALIFIER.search(text) is None)


def _stated_value(form, clause):
    """The slot value of a first-person statement clause that begins with 我 or I ("我不吃辣", "I prefer luxury
    hotels", "记住我喜欢川菜"), else None. A bare value ("豪华酒店") is a statement only when it is the whole turn (the
    old rule); inside a mixed turn it may be a question's topic ("豪华酒店，三晚多少钱"), so it never counts here."""
    text = _REMEMBER.sub('', clause.strip())
    if _FIRST_PERSON.match(text) is None:
        return None
    if form.fullmatch(_TRAVEL_QUALIFIER.sub('', text.rstrip('.。!！'))) is None:
        return None
    return _value(form, clause)


def _stated_any(clause):
    return any(_stated_value(form, clause) is not None for form in _FORMS.values())


def _mixed_values(form, original):
    """Values of the slot stated in a mixed turn, or None when any clause is not one of the allowed kinds."""
    clauses = [(clause, end) for clause, end in _CLAUSE.findall(original) if clause.strip()]
    values = set()
    for index, (clause, end) in enumerate(clauses):
        asked = '?' in end or '？' in end or _QUESTION_END.search(clause) is not None
        value = _stated_value(form, clause)
        if value is not None:
            if asked:
                return None
            values.add(value)
        elif _stated_any(clause):
            if asked:
                return None
        elif _REMEMBER_ALONE.fullmatch(clause.strip()):
            if index + 1 >= len(clauses) or _stated_value(form, clauses[index + 1][0]) is None:
                return None
        elif _SMALL_TALK.fullmatch(clause.strip()):
            continue
        elif not _request(clause):
            return None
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
