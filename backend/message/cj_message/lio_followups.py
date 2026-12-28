"""Answer follow-ups for the one-screen layout (W2-1, #1727): fixed action buttons, bounded chips.

Pure functions, no I/O and no wire format. The server chooses which buttons an answer may carry
(`allowed_actions`); the model never writes a tool name, a parameter, a coordinate, a URL or a
button label. Anything outside the list is dropped, and a model chip that is too long or has
control characters is dropped, so a bad follow-up never fails the answer.

The buttons match what the App registers today (`LioToolRegistry`, #1724): `payment-guide` takes
no parameters and `taxi` takes `destination`, `destinationEN`, `address`, `lat`, `lng`. A button
for a tool or a parameter the App does not register yet (a payment troubleshooting section, a
saved trip) is added together with the App, as a table row and a test, not before.

    {"tool": "payment-guide", "parameters": {}, "label": "打开支付开通指南"}
    {"tool": "taxi", "parameters": {} | {"destination", "lat", "lng", ...}, "label": "打车" | "打车去这里"}
    {"tool": "arrival", "parameters": {}, "label": "打开落地模式"}

`arrival` (#1595) opens Arrival Mode, which the App shows only when `G2CArrivalModeEnabled` is on; the
server sends it only while `CJ_LIO_ARRIVAL_BUTTON=on` (off by default), so a build without Arrival Mode
does not get a button it cannot open.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
import secrets
import time

from . import lio_chip_table

VERSION = 'LIO-answer-followups.1'
MAX_ACTIONS = 2
MAX_CHIPS = 3
MAX_PARAMETERS = 8
MAX_VALUE_CHARS = 200
MAX_PARAMETERS_BYTES = 600
CHIP_LABEL_LIMIT = {'zh': 12, 'en': 24}
TICKET_SECONDS = 24 * 3600
_TICKET = re.compile(r'[A-Za-z0-9_-]{43}')

_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f​-‏ -‮⁠-⁤﻿]')
_LNG = re.compile(r'-?[0-9]{1,3}(?:\.[0-9]{1,6})?')
_LAT = re.compile(r'-?[0-9]{1,2}(?:\.[0-9]{1,6})?')
# GCJ-02 only covers mainland China; the box is a coarse guard, not a border.
_CHINA_LNG, _CHINA_LAT = (73.0, 136.0), (3.0, 54.0)

# tool -> {parameter name: required}; the App's route declares the same names and drops any other key.
_PARAMETER_NAMES = {
    'payment-guide': {},
    'arrival': {},
    'taxi': {'destination': False, 'destinationEN': False, 'address': False, 'lat': False, 'lng': False},
}

LABELS = {
    'payment_setup': ('打开支付开通指南', 'Payment setup guide'),
    'taxi_to': ('打车去这里', 'Taxi there'),
    'taxi': ('打车', 'Get a taxi'),
    'arrival': ('打开落地模式', 'Arrival Mode'),
}
LABELS_I18N = {
    'payment_setup': {
        'fr': 'Guide de paiement',
        'ja': '支払い設定ガイド',
        'ru': 'Гид по оплате',
        'es': 'Guía de pagos',
        'ko': '결제 설정 안내',
        'de': 'Zahlungs-Guide',
    },
    'taxi_to': {
        'fr': 'Taxi vers ce lieu',
        'ja': 'ここへタクシー',
        'ru': 'Такси туда',
        'es': 'Taxi hasta aquí',
        'ko': '여기까지 택시',
        'de': 'Taxi dorthin',
    },
    'taxi': {
        'fr': 'Prendre un taxi',
        'ja': 'タクシーを呼ぶ',
        'ru': 'Вызвать такси',
        'es': 'Pedir un taxi',
        'ko': '택시 타기',
        'de': 'Taxi nehmen',
    },
    'arrival': {
        'fr': 'Mode arrivée',
        'ja': '到着モード',
        'ru': 'Режим прибытия',
        'es': 'Modo llegada',
        'ko': '도착 모드',
        'de': 'Ankunftsmodus',
    },
}


def _pick_pair(pair, extra, locale):
    from cj_api.i18n_locales import i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return pair[0 if locale == 'zh' else 1]
    code = normalize_locale(locale)
    if code == 'zh':
        return pair[0]
    return extra.get(code, pair[1])


def _chip_limit(locale):
    from cj_api.i18n_locales import i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return CHIP_LABEL_LIMIT['zh' if locale == 'zh' else 'en']
    return CHIP_LABEL_LIMIT['zh' if normalize_locale(locale) == 'zh' else 'en']

# #1595: the Arrival Mode button, off unless CJ_LIO_ARRIVAL_BUTTON=on (worker.env). Only 'off' and 'on' are values,
# as for the other CJ_LIO_* switches.
ARRIVAL_SWITCH = 'CJ_LIO_ARRIVAL_BUTTON'


def arrival_button_enabled():
    value = os.environ.get(ARRIVAL_SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit ' + ARRIVAL_SWITCH + ' value required')
    return value == 'on'

_PAYMENT = re.compile(r'支付宝|微信支付|alipay|wechat\s*pay|weixin\s*pay|付款|移动支付|扫码|银行卡|信用卡|'
                      r'visa\s+(?:card|credit|debit)|mastercard|pay(?:ing)?\s+with\b|\bpay(?:ing|ment)?\b|怎么付|如何支付', re.I)
# The first hours in China: entering at the border, the arrival card, the moment of landing. Narrower than the chip
# table's 'entry' topic: a visa or visa-free question on its own (eligibility, length of stay) is answered by the facts,
# not by this checklist. A domestic arrival (a train reaching Chengdu, back at the hotel), "local customs" (manners)
# and leaving the mainland (出境, a tax refund at customs, crossing to Hong Kong) are not arriving in China.
_ARRIVAL = re.compile(r'入境|入关|边检|海关|刚落地|刚下飞机|(?:落地|抵达|到达|飞到|来到|到了)\s*(?:中国|大陆|内地)|'
                      r'通关(?:要|需要|手续|时间|排队|流程|多久|快|慢|吗|材料)|(?:机场|入境|口岸)通关|'
                      r'\barrival (?:card|hall|form)\b|\b(?:on|upon|after) arrival\b|'
                      r'\bjust (?:landed|arrived)(?: (?:in|at|into))? (?:mainland )?china\b|'
                      r'\b(?:land(?:s|ed|ing)?|arriv(?:e|es|ed|ing)|fl(?:y|ying|ew|own)) (?:in|into|to|at) (?:mainland )?china\b|'
                      r'\bimmigration\b|\bcustoms (?:check|control|clearance|declaration|form|line|queue)s?\b|'
                      r'\b(?:through|clear(?:ing)?|pass(?:ing)?) customs\b|\bpassport control\b|\bborder control\b|'
                      r'\bentry (?:card|rules?|requirements?)\b', re.I)
_LEAVING = re.compile(r'退税|离境|出境|回国|离开(?:中国|大陆|内地)|'
                      r'tax[- ]?(?:refund|free)|\bleav(?:e|ing) china\b|\bdepart', re.I)
# Crossing to Hong Kong, Macau or Taiwan is leaving the mainland, unless it is the plan for after entering China
# ("入境以后去香港玩"); entering one of them (入境香港) is never arriving in China.
_TO_HKMT = re.compile(r'(?:入境|到|去|回|往)(?:香港|澳门|台湾)|\bto (?:hong kong|macau|macao|taiwan)\b', re.I)
_ENTER_HKMT = re.compile(r'入境(?:香港|澳门|台湾)|\benter(?:ing)? (?:hong kong|macau|macao|taiwan)\b', re.I)
_AFTER_ENTRY = re.compile(r'入境(?:中国|大陆|内地)?(?:以后|之后|后)|\bafter (?:entering|arriving in|landing in) china\b', re.I)
_TAXI = re.compile(r'打车|打的|叫车|叫个车|出租车|网约车|滴滴|\bdidi\b|\btaxis?\b|\bcabs?\b|\buber\b|\bride[- ]?hail', re.I)


@dataclass(frozen=True)
class Action:
    tool: str
    parameters: dict
    label: str

    def wire(self):
        return dict(tool=self.tool, parameters=dict(self.parameters), label=self.label)


@dataclass(frozen=True)
class FollowupHint:
    """What the answer step tells the follow-up step: the one missing fact the answer ends by asking about
    (a `lio_tasks` field such as 'dates'), so the chips can be answers to it. Not a wire value, not model text.
    Only the worker's answer path asks for it (`lio_layout`); the exploration answer never receives one."""
    missing: str


@dataclass(frozen=True)
class Destination:
    """A place the server already sent in this answer's tool evidence; never model text."""
    name_zh: str
    location: str  # "lng,lat" GCJ-02
    address_zh: str | None = None
    name_en: str | None = None


def _clean(value):
    """A parameter value: a string without control characters, stripped, non-empty, bounded."""
    if type(value) is not str or _CONTROL.search(value):
        return None
    value = value.strip()
    return value if 0 < len(value) <= MAX_VALUE_CHARS else None


def _in_china(lng, lat):
    if _LNG.fullmatch(lng) is None or _LAT.fullmatch(lat) is None:
        return False
    return _CHINA_LNG[0] <= float(lng) <= _CHINA_LNG[1] and _CHINA_LAT[0] <= float(lat) <= _CHINA_LAT[1]


def valid_location(value):
    """'lng,lat' with at most six decimals, inside the mainland China box."""
    lng, comma, lat = value.partition(',') if type(value) is str else ('', '', '')
    return bool(comma) and _in_china(lng, lat)


def checked_parameters(tool, parameters):
    """The parameters when the tool and every value pass the App registry rules, else None."""
    names = _PARAMETER_NAMES.get(tool)
    if names is None or type(parameters) is not dict or len(parameters) > MAX_PARAMETERS or not set(parameters) <= set(names):
        return None
    cleaned = {}
    for name, value in parameters.items():
        value = _clean(value)
        if value is None:
            return None
        cleaned[name] = value
    # A destination needs its Chinese name and both coordinates together; half a destination is dropped.
    if tool == 'taxi' and cleaned and (not {'destination', 'lat', 'lng'} <= set(cleaned)
                                      or not _in_china(cleaned['lng'], cleaned['lat'])):
        return None
    if len(json.dumps(cleaned, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')) > MAX_PARAMETERS_BYTES:
        return None
    return cleaned


def topics(question):
    """Which button topics a question is about: payment, taxi, arrival."""
    found = [name for name, pattern in (('payment', _PAYMENT), ('taxi', _TAXI)) if pattern.search(question)]
    leaving = _LEAVING.search(question) or _ENTER_HKMT.search(question) or (
        _TO_HKMT.search(question) and not _AFTER_ENTRY.search(question))
    if _ARRIVAL.search(question) and not leaving:
        found.append('arrival')
    return found


def allowed_actions(question, locale, *, destination=None, arrival=None):
    """The buttons this answer may carry, at most MAX_ACTIONS, in a fixed order (payment, taxi, arrival).

    `destination` is a Destination taken from this run's tool evidence (never from the model).
    `arrival` says whether the Arrival Mode button may be offered; None reads CJ_LIO_ARRIVAL_BUTTON.
    Labels come from the fixed table.
    """
    found = topics(question)
    actions = []
    if 'payment' in found:
        actions.append(Action('payment-guide', {}, _pick_pair(LABELS['payment_setup'], LABELS_I18N['payment_setup'], locale)))
    if 'taxi' in found:
        parameters = {}
        key = 'taxi'
        if destination is not None and valid_location(destination.location) and _clean(destination.name_zh):
            lng, _, lat = destination.location.partition(',')
            parameters = {'destination': destination.name_zh.strip(), 'lat': lat, 'lng': lng}
            for name, value in (('address', destination.address_zh), ('destinationEN', destination.name_en)):
                if _clean(value):
                    parameters[name] = value.strip()
            key = 'taxi_to'
        actions.append(Action('taxi', parameters, _pick_pair(LABELS[key], LABELS_I18N[key], locale)))
    if 'arrival' in found and len(actions) < MAX_ACTIONS and (arrival_button_enabled() if arrival is None else arrival):
        actions.append(Action('arrival', {}, _pick_pair(LABELS['arrival'], LABELS_I18N['arrival'], locale)))
    return [action for action in actions if checked_parameters(action.tool, action.parameters) is not None][:MAX_ACTIONS]


def pick_actions(offered, chosen):
    """The model's chosen buttons, as indexes into `offered`; anything outside the list is dropped."""
    picked = []
    for item in chosen if type(chosen) is list else []:
        if type(item) is int and not isinstance(item, bool) and 0 <= item < len(offered) and offered[item] not in picked:
            picked.append(offered[item])
    return picked[:MAX_ACTIONS]


def chips(raw, locale, *, forbidden=()):
    """Model chips (a list of label strings) that pass the length and character rules, at most MAX_CHIPS.

    A chip that repeats an action label, repeats another chip or has a control character is dropped.
    """
    limit = _chip_limit(locale)
    kept = []
    for label in raw if type(raw) is list else []:
        if type(label) is not str or _CONTROL.search(label):
            continue
        label = ' '.join(label.split())
        if not 1 <= len(label) <= limit or label in kept or label in forbidden:
            continue
        kept.append(label)
    return kept[:MAX_CHIPS]


# Tap-to-ask questions, chosen by the code from the topic of the traveler's question and reviewed here,
# not written by the model. The App sends the label back as the next question; it is an ordinary
# question to Lio, so a chip cannot ask for anything a typed question could not.
#
# The first two rows are the original payment and taxi topics (#1727). The other topics, and the answers
# to the one fact an answer still asks for, live in `lio_chip_table` (#1978).
CHIP_TABLE = {
    'payment': (('付不了怎么办', 'What if payment fails?'), ('哪些地方不能用', "Where can't I use it?"),
                ('怎么开通地铁乘车码', 'How do I ride the metro?')),
    'taxi': (('打车怎么付款', 'How do I pay a taxi?'), ('怎么告诉司机去哪', 'How to tell the driver?'),
             ('机场打车注意什么', 'Airport taxi tips')),
}
CHIP_TABLE_I18N = {
    'payment': (
        {'fr': 'Si ça ne passe pas ?', 'ja': '決済できない時は？', 'ru': 'Если оплата не прошла?', 'es': '¿Si falla el pago?', 'ko': '결제가 안 되면?', 'de': 'Was bei Zahlungsfehler?'},
        {'fr': 'Où est-ce refusé ?', 'ja': '使えない場所は？', 'ru': 'Где не принимают?', 'es': '¿Dónde no funciona?', 'ko': '안 되는 곳은?', 'de': 'Wo klappt es nicht?'},
        {'fr': 'Payer le métro ?', 'ja': '地下鉄の乗車方法は？', 'ru': 'Как оплатить метро?', 'es': '¿Cómo uso el metro?', 'ko': '지하철 타는 법?', 'de': 'Wie zahle ich U-Bahn?'},
    ),
    'taxi': (
        {'fr': 'Comment payer un taxi ?', 'ja': 'タクシーの払い方は？', 'ru': 'Как платить в такси?', 'es': '¿Cómo pago el taxi?', 'ko': '택시비 결제 방법?', 'de': 'Wie zahle ich das Taxi?'},
        {'fr': 'Indiquer la destination', 'ja': '行き先の伝え方は？', 'ru': 'Как сказать куда ехать?', 'es': 'Cómo indicar el destino', 'ko': '목적지 말하는 법?', 'de': 'Ziel dem Fahrer zeigen'},
        {'fr': 'Taxi à l’aéroport', 'ja': '空港タクシーの注意', 'ru': 'Такси из аэропорта', 'es': 'Consejos en aeropuerto', 'ko': '공항 택시 팁', 'de': 'Tipps fürs Flughafentaxi'},
    ),
}

# "Save to my trips" (#1976): the chip is an ordinary typed question, and the server reads it as the traveler
# asking to save (`SAVE_ASSENT`); it is offered only after an answer that suggests a plan. The label must
# stay one that `SAVE_ASSENT` accepts in both languages (a test pins it).
SAVE_CHIP = ('保存到行程', 'Save to my trips')
# Staged draft only — NOT emitted by chips_for() until SAVE_ASSENT accepts these 6 locales.
SAVE_CHIP_I18N = {
    'fr': 'Enregistrer le voyage',
    'ja': '旅程に保存',
    'ru': 'Сохранить поездку',
    'es': 'Guardar en mis viajes',
    'ko': '여행에 저장',
    'de': 'Zur Reise speichern',
}

_PLAN_REQUEST = re.compile(r'规划|安排[^。？！?!]{0,6}(?:行程|几天)|行程|玩\s*[0-9一二三四五六七八九十两]+\s*天|[0-9一二三四五六七八九十两]+\s*天(?:游|行程)|'
                           r'\bplan (?:my|a|the|our|\d)|\bitinerar|\b\d+[- ]days?\b[^.?!]{0,20}\b(?:trip|plan|itinerary)|\bday[- ]by[- ]day\b', re.I)

# Topic classifier for the chip table: first match order is the order of the answers' usefulness, not alphabetical.
_TOPIC_PATTERNS = (
    ('entry', re.compile(r'签证|免签|入境|出境|过境|海关|护照|visa|passport|immigration|customs|entry (?:rule|require)|border', re.I)),
    ('money', re.compile(r'汇率|换钱|换汇|兑换|人民币|现金|取款|\bATM\b|小费|预算|花费|多少钱|价格|费用|exchange rate|currency|\bcash\b|\bRMB\b|\bCNY\b|\btip(?:ping)?\b|budget|how much|\bcost', re.I)),
    ('network', re.compile(r'手机卡|流量|\bSIM\b|\beSIM\b|WiFi|Wi-Fi|网络|上网|翻译|\bVPN\b|微信(?!支付)|谷歌|Google|漫游|roaming|internet|data plan|translat', re.I)),
    ('stay', re.compile(r'酒店|住宿|民宿|旅馆|青旅|入住|退房|住哪|住在|哪个区域住|(?:which|where)[^?.]{0,30}\bstay\b|hotel|hostel|accommodat|check[- ]?in|check[- ]?out|where to stay|airbnb', re.I)),
    ('food', re.compile(r'吃|餐|饭|菜|小吃|咖啡|早餐|美食|清真|素食|restaurant|eat\b|food|dish|breakfast|lunch|dinner|halal|vegetarian|street snack', re.I)),
    ('route', re.compile(r'怎么去|怎么走|路线|地铁|公交|高铁|火车|机场|打车|交通|航班|换乘|metro|subway|bus\b|train|airport|route|how (?:do|can) i get (?:to|from)|get from|transfer', re.I)),
    ('sight', re.compile(r'景点|景区|博物馆|故宫|长城|公园|寺|预约|门票|开放|参观|拍照|sight|museum|palace|wall\b|park\b|temple|ticket|attraction|visit|open(?:ing)? hours|forbidden city|great wall', re.I)),
    ('trip', _PLAN_REQUEST),
)

# The order the topic chips are tried when the traveler's question has several topics, and the topic that fills
# the gap when it has none (every normal answer gets chips, #1978).
FALLBACK_TOPIC = 'trip'
MIN_CHIPS = 2


def chip_topics(question):
    """The chip-table topics a question is about, in the table's priority order (payment and taxi included)."""
    found = []
    for name, pattern in _TOPIC_PATTERNS:
        if pattern.search(question):
            found.append(name)
    return found


def is_plan_request(question):
    return _PLAN_REQUEST.search(question) is not None


def _rows(section, group, locale):
    base_rows = lio_chip_table.TABLE[section][group]
    extra_rows = lio_chip_table.TABLE_I18N[section][group]
    return [lio_chip_table.pick_row(base, extra, locale) for base, extra in zip(base_rows, extra_rows, strict=True)]


def _spread(rows, question, count, *, skip=()):
    """`count` rows from `rows`, starting at a fixed point that depends on the question, so a topic does not
    always show the same first rows but the same question always shows the same ones (testable)."""
    if not rows:
        return []
    start = int.from_bytes(sha256(question.encode('utf-8', 'replace')).digest()[:4], 'big') % len(rows)
    picked = []
    for offset in range(len(rows)):
        label = rows[(start + offset) % len(rows)]
        if label not in skip and label not in picked:
            picked.append(label)
        if len(picked) == count:
            break
    return picked


def chips_for(question, locale, *, missing=None, plan_answer=None):
    """The chip labels for this answer, at most MAX_CHIPS, each checked by `chips`.

    Order: (1) the answers to the one fact the answer still asks for (`missing` is a task field such as
    'dates', mapped to a table group), at most two; (2) the original payment/taxi rows when the question
    is about them; (3) "Save to my trips" after an answer that suggests a plan (`plan_answer`, default: the
    question asks for one); (4) rows of the question's topics, then the fallback topic, so a normal answer
    never has fewer than MIN_CHIPS when the table has them.
    """
    labels = []

    def add(rows):
        for label in rows:
            if label not in labels and label != question.strip():
                labels.append(label)

    group = lio_chip_table.MISSING_TO_GROUP.get(missing)
    if group is not None:
        add(_rows('missing_info', group, locale)[:2])
    for topic in topics(question):
        rows = CHIP_TABLE.get(topic)
        if rows:
            extra_rows = CHIP_TABLE_I18N[topic]
            add([_pick_pair(row, extra, locale) for row, extra in zip(rows, extra_rows, strict=True)])
            break
    if is_plan_request(question) if plan_answer is None else plan_answer:
        # Emit SAVE_CHIP[1] ('Save to my trips') for all non-zh locales until SAVE_ASSENT accepts
        # the 5 new-locale labels, preserving the SAVE_ASSENT contract above.
        add([_pick_pair(SAVE_CHIP, {}, locale)])
    for topic in (*chip_topics(question), FALLBACK_TOPIC):
        if len(labels) >= MAX_CHIPS:
            break
        add(_spread(_rows('topics', topic, locale), question, MAX_CHIPS - len(labels), skip=labels))
    return chips(labels, locale)


def label_sha256(label):
    """Exactly the bytes the App sends back as the question text; no normalisation."""
    return sha256(label.encode('utf-8')).hexdigest()


def new_tickets(count):
    """Fresh one-time tickets: 32 random bytes, 43 characters of base64url."""
    return [secrets.token_urlsafe(32) for _ in range(count)]


def valid_ticket(value):
    return type(value) is str and _TICKET.fullmatch(value) is not None


def followups_payload(actions, chips_with_tickets, *, now=None):
    """What the worker stores for a row: the buttons, the chips with their tickets and the issue time."""
    return dict(actions=list(actions), chips=[dict(label=label, ticket=ticket) for label, ticket in chips_with_tickets],
                issued_at=int(time.time() if now is None else now))


def wire_followups(payload, *, now=None):
    """The `followups` object for a timeline row from a stored payload, or None when nothing valid is left.

    The stored record was written by the server; the read re-checks it anyway so a damaged record can
    never put an unlisted tool, a bad parameter or a malformed ticket on the wire. A chip keeps its
    ticket for 24 hours after it was offered; after that it is shown without one (not tappable).
    """
    if type(payload) is list:
        payload = dict(actions=payload)   # the first record format: buttons only
    if type(payload) is not dict or set(payload) - {'actions', 'chips', 'issued_at'}:
        return None
    kept = []
    for item in payload.get('actions') if type(payload.get('actions')) is list else []:
        if (type(item) is not dict or set(item) != {'tool', 'parameters', 'label'} or type(item['label']) is not str
                or not item['label'] or len(item['label']) > 24 or _CONTROL.search(item['label'])):
            continue
        parameters = checked_parameters(item['tool'], item['parameters'])
        if parameters is not None and parameters == item['parameters']:
            kept.append(dict(tool=item['tool'], parameters=parameters, label=item['label']))
    issued = payload.get('issued_at')
    fresh = type(issued) is int and 0 <= int(time.time() if now is None else now) - issued < TICKET_SECONDS
    shown = []
    for item in payload.get('chips') if type(payload.get('chips')) is list else []:
        if type(item) is not dict or set(item) - {'label', 'ticket'} or type(item.get('label')) is not str:
            continue
        label = item['label']
        if not label or len(label) > 24 or _CONTROL.search(label) or label != ' '.join(label.split()) or any(c['label'] == label for c in shown):
            continue
        chip = dict(label=label)
        if fresh and valid_ticket(item.get('ticket')):
            chip['ticket'] = item['ticket']
        shown.append(chip)
    result = dict(version=VERSION)
    if kept[:MAX_ACTIONS]:
        result['actions'] = kept[:MAX_ACTIONS]
    if shown[:MAX_CHIPS]:
        result['chips'] = shown[:MAX_CHIPS]
    return result if len(result) > 1 else None
