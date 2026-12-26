"""Skip the memory extraction call for a turn with no preference in it, behind CJ_LIO_MEMORY_EXTRACT_GATE.

`LioMemoryExtraction.extract` runs a separately metered model call (`memory.lio_extract.1`) before the answer's
`completed` event. Its only model input is the traveler's own message. For a plain question ("how do I get to the
Bund?") that call finds nothing and only delays the answer by 1.5-3 s.

`0` (the default) changes nothing. `1` turns the gate on only for the accounts in
CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON, a required list of its own: not set, empty, not JSON, too deeply nested,
not a list of non-empty strings or with a repeated name = off for everybody. Any other switch value = off and one
audit line; nothing here ever raises into a worker.

For a gated account, a message with no preference cue (`has_preference_cue`) is treated like the no-consent path:
nothing is prepared, no model is called, nothing is written.

The width is guaranteed by the form layer (`_forms` below): the publication rule
(`lio_memory_preferences.supported_preference`) writes only a turn whose every statement fully matches one of the
pilot's preference forms (`_FORMS`), or (#2065) a mixed turn in which one clause fully matches a form as a first-person
statement. Either way a form matches somewhere in the text, and any such form anywhere in the text is a cue here, so
no writable turn can be gated (property test `test_lio_memory_gate.Writable`, which builds mixed turns too). Relaxing
that rule further must change this module in the same PR.
The heuristic word lists (first person + verb, bare preference words, statements about oneself) only widen it further:
letting a plain question through costs one call, gating a preference loses it.
"""
import json
import logging
import os
import re

SWITCH = 'CJ_LIO_MEMORY_EXTRACT_GATE'
SUBJECTS = 'CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON'
EVERYONE = 'all'
_audit = logging.getLogger('cj_usage.audit')


def gate_on():
    """True only for an explicit `1`; anything else but `0` is logged once per read and counts as off."""
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_MEMORY_EXTRACT_GATE_INVALID value_length=%d mode=off', len(value))
        return False
    return value == '1'


def gate_subjects():
    """The accounts the gate is on for; empty while the switch is off or the list is not set, empty or unusable."""
    if not gate_on():
        return frozenset()
    raw = os.environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return frozenset()
    if raw == EVERYONE:
        return EVERYONE
    try:
        values = json.loads(raw)
        # Types are checked before the distinctness test: set() of a nested list would raise TypeError.
        if (type(values) is not list
                or any(type(value) is not str or not value.strip() for value in values)
                or len(set(values)) != len(values)):
            raise ValueError('memory extract gate subjects must be distinct non-empty names')
    except (ValueError, RecursionError) as error:   # a 100000-deep `[` value raises RecursionError: still off
        _audit.warning('LIO_MEMORY_EXTRACT_GATE_SUBJECTS_INVALID error=%s mode=off', type(error).__name__)
        return frozenset()
    return frozenset(values)


def gate_for(scope):
    """True only for an account scope on the list (or ``'all'``) while the switch is `1`; a missing scope is off."""
    if scope is None:
        return False
    subjects = gate_subjects()
    if not subjects:
        return False
    if subjects == EVERYONE:
        return True
    from .local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}


# --- the cue detector -------------------------------------------------------------------------------------------
# English words are bounded by ASCII letters only (`\b` would not separate `是vegetarian`, since CJK is \w too).
_L, _R = r'(?<![A-Za-z])', r'(?![A-Za-z])'

_FIRST_EN = r"(?:I|I'm|I’m|I've|I’ve|I'd|I’d|I'll|I’ll|me|my|myself|we|we're|we’re|we've|we’ve|we'd|we’d|us|our|ours)"
_VERBS_EN = (r"like[sd]?|liking|love[sd]?|prefer(?:s|red|ence)?|hate[sd]?|dislike[sd]?|avoid(?:s|ed|ing)?|"
             r"want(?:s|ed)?|need(?:s|ed)?|don'?t|don’t|do not|doesn'?t|not|no|never|can'?t|can’t|cannot|won'?t|won’t|"
             r"usually|always|often|normally|generally|only|rather|enjoy(?:s|ed)?|wish|hope|mind|afraid|scared|"
             r"allergic|intolerant|eat|drink|get (?:car|sea|motion|air)?sick|travel(?:l?ing)? with|with|into|fan of")
_FIRST_ZH = r'(?:我们|我|咱们|咱|俺|本人|自己)'
_VERBS_ZH = (r'喜欢|不喜欢|爱|讨厌|偏好|偏爱|想要|想|不想|不要|别|怕|受不了|习惯|倾向|更喜欢|最好|希望|需要|要|得|会晕|晕|'
             r'过敏|不吃|不喝|只吃|吃素|不能吃|不太能|吃不了|吃不惯|不习惯|戒|对|是|带|一般|平时|通常|总是|从不|一直|比较')

_WORDS_EN = (
    r"vegetarian|vegan|veggie|pescatarian|halal|kosher|gluten|celiac|coeliac|lactose|dairy|allerg[a-z]*|intoleran[a-z]*|"
    r"diet(?:ary)?|spicy|spice|mild|bland|no spice|chil(?:l?i|e)s?|pork|beef|lamb|mutton|meat|seafood|shellfish|fish|"
    r"nuts?|peanuts?|eggs?|alcohol|beer|wine|teetotal(?:er|ler)?|sober|sweet|savou?ry|sour|salty|cantonese|sichuan|"
    r"wheelchair|stroller|pram|buggy|accessib[a-z]*|mobility|elevators?|lifts?|stairs|cane|walker|"
    r"budget|cheap(?:er|est|ly)?|afford[a-z]*|inexpensive|save money|splurge|luxur[a-z]*|upscale|boutique|fancy|"
    r"quiet(?:er|est)?|noisy|crowds?|crowded|relax(?:ed|ing)?|leisurely|slow(?:er)?|pace[sd]?|paced|packed|"
    r"rush(?:ed)?|early riser|early bird|night owl|late|lie in|sleep in|kids?|children|child|toddlers?|bab(?:y|ies)|"
    r"infants?|teens?|elderly|seniors?|parents?|grand(?:ma|pa|parents?|mother|father)|mom|mum|dad|mother|father|wife|"
    r"husband|partner|son|daughter|family|pets?|dogs?|cats?|hotels?|hostels?|airbnb|homestay|stays?|staying|lodging|"
    r"window seat|aisle|motion sickness|carsick|car sick|seasick|airsick|heights|museums?|art|history|"
    r"architecture|nature|scenic|food markets?|local food|cuisine|walking|hik(?:e|es|ing)|shopping|nightlife|"
    r"favou?rite|prefer[a-z]*|hate|dislike|remember|always|never|usually|avoid[a-z]*|without|"
    # requests about how rather than what ("no MSG", "fewer temples", "trains over planes", "non-smoking room")
    r"no(?= [a-z])|non[- ]?smoking|smok(?:e|ing|er)|less|fewer|lots of|plenty of|not too|nothing too|too (?:much|many)|"
    r"touristy|instead of|rather than|over (?:planes?|flights?|trains?|buses|taxis?|cars?|driving|the metro|the subway)|"
    r"double bed|twin beds?|king bed|floor|"
    # diet, rhythm, comfort, company and stamina said without any of the words above
    r"foodies?|street food|keto|paleo|low[- ]?(?:salt|sodium|sugar|fat|carbs?)|sugar[- ]free|dairy[- ]free|caffeine|"
    r"decaf|organic|solo|alone|by myself|light sleeper|heavy sleeper|morning person|night person|hidden gems?|"
    r"off the beaten|locals?|take it easy|downtime|mid[- ]range|(?:three|four|five|3|4|5)[- ]star|apartment|"
    r"honeymoon|couple|friends?|girlfriends?|boyfriend|fit|fitness|stamina|energy|tired|walk far|long walks|"
    r"cold|heat|hot weather|sun")
_WORDS_ZH_HOW = (r'少走|走路|少安排|多安排|多一点|少一点|松一点|宽松|别太|太赶|别安排|不安排|不去|不行|不能|不太|不爱|不怎么|爬|'
                 r'海拔|高反|无烟|吸烟|大床|双床|楼层|房型|'
                 r'怕冷|怕热|怕晒|怕累|怕吵|带娃|娃|低糖|少糖|无糖|低脂|少油|少盐|清汤|内脏|吃不惯|西餐|中餐|爱吃|只喝|咖啡|'
                 r'喜静|喜欢热闹|热闹|不赶|穷游|富游|五星|四星|三星|星级|档次|好一点|走不动|体力|膝盖|久站|容易累|'
                 r'年纪大|岁数大|上年纪|一个人|独自|闺蜜|朋友|同事|蜜月|情侣|夫妻|自然醒|午休|小众|网红|地道|')
_WORDS_ZH = _WORDS_ZH_HOW + (
    r'素食|吃素|斋|清真|穆斯林|犹太|佛教|信佛|拜佛|不辣|微辣|少辣|免辣|中辣|特辣|辣|清淡|重口|口味|甜口|咸口|酸口|忌口|过敏|'
    r'乳糖|麸质|海鲜|猪肉|牛肉|羊肉|鱼|虾|蟹|花生|坚果|鸡蛋|香菜|葱|蒜|酒|轮椅|婴儿车|推车|无障碍|电梯|楼梯|腿脚|行动不便|'
    r'预算|便宜|实惠|经济|省钱|划算|豪华|奢华|高端|高档|精品|安静|清静|吵|人多|人少|拥挤|轻松|慢|悠闲|休闲|紧凑|'
    r'节奏|早起|晚起|睡懒觉|孩子|小孩|儿童|宝宝|婴儿|老人|长辈|父母|爸妈|爸爸|妈妈|爷爷|奶奶|外公|外婆|老婆|老公|太太|'
    r'丈夫|妻子|儿子|女儿|家人|一家|宠物|狗|猫|住|酒店|民宿|青旅|宾馆|客栈|靠窗|靠过道|不坐|晕车|晕船|晕机|恐高|'
    r'博物馆|美术馆|艺术|建筑|历史|自然风景|漫步|美食|菜市场|粤菜|川菜|当地菜|徒步|爬山|购物|夜生活|'
    r'喜欢|偏好|偏爱|讨厌|受不了|习惯|倾向|希望|最好|不想|不要|记住|别忘|以后|下次|每次|平时|通常|总是|从不|一直')

# Any of the words on its own is a cue, which already covers "I / my / we ... within a few characters of a word".
_CUE = re.compile(
    _L + r'(?:' + _WORDS_EN + r')' + _R
    + r'|(?:' + _WORDS_ZH + r')'
    # first person + a preference verb, Chinese, English or mixed ("我prefer", "I 不吃辣"), within a short gap
    + r'|' + _L + _FIRST_EN + _R + r".{0,20}?" + _L + r'(?:' + _VERBS_EN + r')' + _R
    + r'|' + _FIRST_ZH + r'.{0,20}?(?:' + _VERBS_ZH + r')'
    + r'|' + _L + _FIRST_EN + _R + r'.{0,12}?(?:' + _VERBS_ZH + r')'
    + r'|' + _FIRST_ZH + r'.{0,12}?' + _L + r'(?:' + _VERBS_EN + r')' + _R,
    re.IGNORECASE | re.DOTALL)
# A sentence about oneself that is not a question ("I'm travelling with my parents.") counts as a cue.
_SENTENCES = re.compile(r'[^.!?。！？;；\n]+[.!?。！？;；]*')
_SELF = re.compile(r"\s*[\"'“‘(（]*\s*(?:(?:I|we|my|our)(?![A-Za-z])|我|咱|俺)", re.IGNORECASE)


def _forms():
    # Every pilot preference form, bounded like the words above. A turn whose statements do not fully match one of
    # these forms is never published (`supported_preference`), so any hit anywhere keeps the existing path.
    from .lio_memory_preferences import _FORMS
    return tuple(re.compile(_L + r'(?:' + form.pattern + r')' + _R, form.flags) for form in _FORMS.values())


_FORM_CUES = None


def has_preference_cue(text):
    """True unless the text is clearly free of any preference; anything that is not a string counts as a cue."""
    global _FORM_CUES
    if type(text) is not str:
        return True
    if _CUE.search(text):
        return True
    for sentence in _SENTENCES.findall(text):
        sentence = sentence.strip()
        if sentence and _SELF.match(sentence) and not sentence.rstrip('.!。！;；"\'”’)）').endswith(('?', '？')):
            return True
    if _FORM_CUES is None:
        _FORM_CUES = _forms()
    return any(form.search(text) for form in _FORM_CUES)


_UNTRUSTED_DATA_MARKERS = ('[screen data', '[visual scan context', 'visual scan context (untrusted')
_EMAIL_PII = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z])')
_LONG_MSG_ERASURE_FALLBACK = re.compile(
    r'(?:\b(?:forget|erase|delete|wipe|'
    r'stop\s+(?:remembering|mentioning|saving|storing|keeping)|'
    r'(?:don[\'’]?t|do\s+not)\s+(?:remember|mention|save|store|keep)|'
    r'(?:clear|remove)\s+(?:all\s+(?:of\s+)?)?(?:my\s+|the\s+|your\s+)?(?:saved\s+|remembered\s+)?(?:memory|memories|preferences?)|'
    r'pause\s+(?:memory|remembering|saving)|off\s+the\s+record)\b'
    r'|忘掉'
    r'|忘记(?!带|拿|订|买|密码|手机|钱包|护照|充电器|房卡|怎么|如何|预约)'
    r'|(?:清除|清空|抹掉)(?:.{0,12}(?:记忆|记录|偏好|信息|内容|这些|这个|上述))?'
    r'|(?:删除|删掉).{0,12}(?:记忆|记录|偏好|信息|内容|酒店|住宿)'
    r'|把.{1,20}(?:忘掉|忘记|删掉|删除|清除|清空|抹掉)'
    r'|别再提|不要再提|别再?记住?|不要再?记住?|暂停记忆|关掉记忆|停止记忆|停止记录)',
    re.I,
)


def should_skip_extract_for_privacy(text):
    """Pre-enqueue privacy filter (NEW-006 / P1-4 fix): blocks sensitive/PII/email/erasure/untrusted-OCR turns
    BEFORE they enter `cj_memory_history_job.batch`, regardless of whether MODEL_V3 is enabled or message length.

    Returns `(skip: bool, reason: str | None)`.
    """
    if type(text) is not str or not text.strip():
        return True, 'empty_or_non_string'
    lowered = text.casefold()
    if any(marker in lowered for marker in _UNTRUSTED_DATA_MARKERS):
        return True, 'untrusted_screen_data'
    from cj_message.lio_memory_commands import classify, extract_mixed_erasure
    cmd = classify(text, safety=False)
    if cmd is not None and cmd.kind in ('forget', 'pause'):
        return True, 'erasure_or_pause_command'
    # Check each line individually so multiline messages ("Forget all my memories\nThanks") never bypass classify().
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        line_cmd = classify(line, safety=False)
        if line_cmd is not None and line_cmd.kind in ('forget', 'pause'):
            return True, 'erasure_or_pause_command'
    if extract_mixed_erasure(text, safety=False) is not None:
        return True, 'mixed_erasure_command'
    # Check trailing/chunked segments if message exceeds extract_mixed_erasure length limit.
    if len(text) > 500:
        for line in re.split(r'[\n\r.!?。！？,，;；]+', text):
            piece = line.strip()
            if not piece:
                continue
            candidates = [piece[-500:]]
            if ' ' in piece:
                tail = piece.rsplit(None, 1)[-1].strip()
                if tail and tail not in candidates:
                    candidates.append(tail)
            for cand in candidates:
                line_cmd = classify(cand[-200:], safety=False)
                if line_cmd is not None and line_cmd.kind in ('forget', 'pause'):
                    return True, 'erasure_or_pause_command'
                if extract_mixed_erasure(cand, safety=False) is not None:
                    return True, 'mixed_erasure_command'
        from cj_message.lio_memory_commands import _NEGATED_FORGET_EN, _NEGATED_FORGET_ZH
        cleaned_long = _NEGATED_FORGET_ZH.sub(' ', _NEGATED_FORGET_EN.sub(' ', text))
        if _LONG_MSG_ERASURE_FALLBACK.search(cleaned_long):
            return True, 'mixed_erasure_command'
    from .lio_memory_preferences import sensitive
    if sensitive(text):
        return True, 'sensitive_health_or_faith'
    from .lio_memory_quote import has_identifier
    if has_identifier(text) or _EMAIL_PII.search(text):
        return True, 'identifier_pii'
    return False, None
