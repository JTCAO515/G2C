"""Latency switch (off by default): skip the planning-intake model call for a clearly generic first question.

Every non-planning Lio message first runs the planning intake model call (a full structured JSON turn) before the ordinary
answer call. For a first question that names no place, no number, no date and no planning, tool or route word, and that asks
about one generic travel topic (paying, getting online, tipping, visas for transit ...), the intake can only say "consult,
no tools, no city", and the code then hands the question to the ordinary answer path exactly as it does for DIRECT_ANSWER.
This module decides that with a closed topic list, a closed vocabulary of plain question words (everything else in the
message must be one of them) and a long list of guards; anything it does not recognise goes to the intake as before. It never decides that something IS a planning request, only that it surely is not one.

Switch: CJ_LIO_SKIP_INTAKE=1 (only 0/1; off unless set) together with CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON, a JSON list of the subject
names it applies to. The list is required: not set, empty, duplicated or unreadable means off for everybody.

#1729 part 2 / #2316 (c-1): CJ_LIO_SKIP_INTAKE_LATER=1 (only 0/1; off unless set; same account list, and only while
CJ_LIO_SKIP_INTAKE is on for the account) also skips a LATER message, but only in a conversation that so far held nothing
but such questions: every earlier eligible turn passes the same generic-question test, and the stored planning context is
the empty consultation those turns leave behind (no fact, no authority, no barrier, no held or failed request), and the
message quotes no earlier message or trip. The intake
would then see a history with nothing to plan from, so it can again only say "consult".
"""
import json
import logging
import os
import re

_TOPIC = re.compile(
    r'支付宝|微信支付|微信|信用卡|银行卡|现金|小费|礼仪|上网|翻墙|vpn|wifi|esim|sim\s*卡|电话卡|google\s*maps|google|whatsapp|gmail|instagram|'
    r'youtube|插座|电压|转换插头|alipay|wechat\s*pay|wechat|visa\s*card|mastercard|credit\s*card|debit\s*card|\btips?\b|tipping|'
    r'etiquette|power\s*adapter|plug\s*adapter|\bvpn\b|\bsim\b|mobile\s*data|roaming|过境免签|visa-free\s*transit',re.I)
# Anything that names a place, a time, an amount, a plan or a tool-backed lookup keeps the intake (a second, independent net).
_GUARD = re.compile(
    r'[0-9０-９]|[一二两三四五六七八九十百]\s*[天日周月号个晚]|'
    r'规划|行程|攻略|安排|计划|路线|路径|玩|游(?!客)|[去到从往](?!中国|国内|这里|那里|哪|当地|外国|国外)[\u4e00-\u9fff]|'
    r'在[\u4e00-\u9fff]{1,6}[市省区县镇]|'
    r'天气|气温|下雨|附近|周边|怎么走|怎么去|怎么坐|地铁|公交|打车|滴滴|高铁|火车|飞机|机场|车站|酒店|民宿|景点|餐厅|饭店|'
    r'明天|后天|今天|昨天|下周|周末|明年|今年|预约|订|预订|保存|取消|不要|别|先不|'
    r'plan|itinerar|trip|route|day|days|week|weekend|tomorrow|today|tonight|next\s|from\s|to\s+the\s|near|nearby|weather|forecast|'
    r'metro|subway|taxi|uber|didi|train|flight|airport|station|hotel|hostel|book|reserve|cancel|save|don.?t|stop|'
    r'[一-鿿]{2,6}(?:市|省|区|县|镇|站|路|街|山|湖|寺|园|馆|桥|岛|塔|城)|'
    r'beijing|shanghai|chengdu|hangzhou|xi.?an|guangzhou|shenzhen|chongqing|wuhan|nanjing|suzhou|tianjin|qingdao|xiamen|kunming|'
    r'guilin|harbin|changsha|zhengzhou|jinan|dalian|shenyang|lhasa|urumqi|hong\s*kong|macau|taipei|hainan|sanya|lijiang|dali|'
    r'北京|上海|成都|杭州|西安|广州|深圳|重庆|武汉|南京|苏州|天津|青岛|厦门|昆明|桂林|哈尔滨|长沙|郑州|济南|大连|沈阳|拉萨|乌鲁木齐|'
    r'香港|澳门|台北|海南|三亚|丽江|大理|敦煌|张家界|黄山|九寨沟',re.I)
# The main net is a closed vocabulary: once the topic words are taken out, EVERY remaining word must be one of these plain
# question words. A date, a companion, a wish, a recommendation, an edit or a confirmation ("春节来", "一家四口", "推荐",
# "改成", "确认", "yes please") is not in it, so such a message keeps the intake.
_ZH_WORDS = sorted((
    '外国游客', '外国人', '外国', '游客', '刚到', '中国', '国内', '在', '怎么', '如何', '怎样', '用', '使用', '能', '可以', '吗', '嘛', '呢',
    '么', '需要', '要', '什么', '条件', '注意', '有', '没有', '吃饭', '的', '和', '还是', '是否', '是不是', '好', '容易', '设置', '注册',
    '开通', '绑定', '护照', '美国', '英国', '加拿大', '澳大利亚', '德国', '法国', '日本', '韩国', '新加坡', '我', '我的', '带', '给',
    '习惯', '一般', '规矩', '哪些', '吗吗'), key=len, reverse=True)
_EN_WORDS = frozenset((
    'can', 'could', 'i', 'use', 'using', 'my', 'in', 'china', 'chinese', 'will', 'would', 'work', 'works', 'and', 'or', 'is', 'it', 'rude',
    'to', 'tip', 'do', 'does', 'need', 'cash', 'should', 'how', 'sign', 'up', 'for', 'easy', 'tourists', 'tourist', 'foreigners',
    'foreigner', 'foreign', 'set', 'setup', 'pay', 'paying', 'payment', 'payments', 'with', 'card', 'cards', 'maps', 'the', 'a', 'an',
    'are', 'accept', 'accepted', 'be', 'what', 'there', 'any', 'account', 'register', 'get', 'me', 'us', 'american', 'british',
    'passport', 'passports', 'rules', 'requirements', 'usual', 'customary', 'expected', 'ok', 'okay'))
_ZH_RUN = re.compile(r'[\u4e00-\u9fff]+')
_EN_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")
_SEPARATORS = re.compile(r'[\s,，.。!！?？、;；:：\'"“”‘’()（）-]+')


def _only_question_words(text):
    """True when, with the topic words removed, nothing but the closed question vocabulary is left."""
    rest = _TOPIC.sub(' ', text.lower())
    for run in _ZH_RUN.findall(rest):
        for word in _ZH_WORDS:
            run = run.replace(word, '')
        if run:
            return False
    rest = _ZH_RUN.sub(' ', rest)
    words = _EN_WORD.findall(rest)
    if any(word.replace("'", '') not in _EN_WORDS and word not in ("i'm", "it's", "what's") for word in words):
        return False
    return _SEPARATORS.sub('', _EN_WORD.sub('', rest)) == ''


_MAX_CHARS = 80
# The 240-hour transit rule is a topic of its own; its number is the only digit that is not a guard.
_TRANSIT_HOURS = re.compile(r'240\s*(?:小时|hours?)', re.I)


EVERYONE = 'all'


def skip_intake_enabled(scope=None):
    value = os.environ.get('CJ_LIO_SKIP_INTAKE', '0')
    if value not in ('0', '1'):
        logging.getLogger('cj_usage.audit').warning('LIO_SKIP_INTAKE_INVALID value_length=%d', len(value))
        return False   # an invalid value never turns it on, and never fails a RUN
    if value == '0' or scope is None:
        return False
    raw = os.environ.get('CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON')
    if raw is None or not raw.strip():
        return False
    if raw == EVERYONE:
        return True
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or len(set(subjects)) != len(subjects) or any(type(s) is not str or not s for s in subjects):
            raise ValueError
    except (ValueError, TypeError, RecursionError):   # a very deeply nested value raises RecursionError: still off
        logging.getLogger('cj_usage.audit').warning('LIO_SKIP_INTAKE_SUBJECTS_UNREADABLE')
        return False
    from .local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}


def generic_first_question(text, *, turns, refs, previous):
    """True only for the first message of a conversation that is surely a generic, tool-free, destination-free question."""
    if previous is not None or refs or len(turns) != 1:
        return False
    return _generic_text(text)


def skip_later_enabled():
    """CJ_LIO_SKIP_INTAKE_LATER: only an explicit `1`; anything else is off and an invalid value is logged, never raised."""
    value = os.environ.get('CJ_LIO_SKIP_INTAKE_LATER', '0')
    if value not in ('0', '1'):
        logging.getLogger('cj_usage.audit').warning('LIO_SKIP_INTAKE_LATER_INVALID value_length=%d', len(value))
        return False
    return value == '1'


# The only planning context a conversation of generic questions leaves: what `consult_flow` stores, nothing else.
_EMPTY_CONSULT_KEYS = frozenset(('authority', 'status', 'facts', 'nonplanning_message_ids'))


def _empty_consultation(previous):
    return (type(previous) is dict and set(previous) <= _EMPTY_CONSULT_KEYS and previous.get('authority') == 'none'
            and previous.get('status') == 'consult' and previous.get('facts') == {}
            and type(previous.get('nonplanning_message_ids', [])) is list)


def _generic_text(text):
    text = text.strip() if type(text) is str else ''
    if not text or len(text) > _MAX_CHARS:
        return False
    # The topic must be present and nothing may name a place, time, amount or plan.
    text = _TRANSIT_HOURS.sub('', text)
    return _TOPIC.search(text) is not None and _GUARD.search(text) is None and _only_question_words(text)


def generic_later_question(text, *, turns, previous, referenced=False):
    """True only for a later message, in a conversation of nothing but generic questions, that is itself one (see above).

    `referenced`: the message carries a quoted earlier message or trip (edit or trip reference); the intake would see it, so
    it is never skipped."""
    if referenced or len(turns) < 2 or not _empty_consultation(previous):
        return False
    return all(_generic_text(getattr(turn, 'text', None)) for turn in turns[:-1]) and _generic_text(text)


def consult_flow(current_index=0):
    """The intake output the model gives such a question: a consultation with no city, dates, party or tool need.

    It goes through the same `parse_flow` validation as a model answer, so everything after it is the unchanged consult path
    (the context record is still written, the question still goes to the detailed answer path). `current_index` is the
    current message's position among the turns the intake would have seen (0 for a first message).
    """
    return dict(version='LIO-planning-intake.8', intent='consult', reply='已了解。', needs_tools=False,
                current_source_index=current_index,
                city=None, start_date=None, duration_days=None, party_size=None, unknown_fields=[], uncertain_fields={},
                field_sources=[], fixed_items=[], extra_fields={}, extra_unknown_fields=[], extra_uncertain_fields={},
                unresolved=[], long_term_requests=[], planning_request_index=None, publication_hold=None, question_fields=[])
