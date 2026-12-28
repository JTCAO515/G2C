"""The intent table (#2652): one place that says, for each kind of message, how it is recognised, what must be
known first, which instruction pack and tools it gets, how many steps, which thinking effort and which output
contract. It replaces the branch chain, the nine intake versions and the three separate keyword tables.

The rows follow the planning document and the old chain's own recognisers; every recogniser is measured on the
routing set (eval/lio_routing, #2688) and each message the rules get wrong is listed there. The list of rows is
settled by the error analysis (#2649). A row stays only while a question in the regression set needs it.
"""
from dataclasses import dataclass
import re
from types import MappingProxyType

TABLE_VERSION = 'intents.2'
CHANNELS = ('model', 'program', 'fixed', 'fixed_only', 'legacy')
# The tools the model can call (lio_harness.tools, #2735).
from .tools import F3_NAMES, NAMES as TOOL_NAMES, OPTIONAL_NAMES, TRANSIT_NAMES  # noqa: E402
from . import contracts  # noqa: E402

# Keep the traveler element names for one-dimensional readers. Intent rows must resolve in the actual table.
CONTRACTS = contracts.ELEMENTS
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
    # F-1 fact cards (cj_fact.card keys) this row always carries in section ⑥, whatever the words (facts.py, #2740)
    cards: tuple = ()


def _p(*patterns):
    return tuple(re.compile(pattern, _I) for pattern in patterns)


INTENTS = (
    # Recognised by the safety gate, never by its own keywords (#2661 writes the fixed lines and the violations).
    Intent('emergency', 'fixed', tools=('visitor_fact',), step_limit=2, contract='fixed_safety', risk='high'),
    # A stay that has run out or is about to, with the traveler in China: the gate's `overstay` kind, never keywords
    # here. The reviewed lines first (go to the exit-entry office, 12367), then the model with the reviewed card of
    # what to do (#2740). Nothing of the entry rules: no entry-policy pack, no entry-rules card, no question about
    # the passport — that card is about entering visa-free, and next to an overstay it reads as "you may stay"
    # (agreed with the safety line, 12-09).
    Intent('overstay', 'fixed', tools=('visitor_fact',), step_limit=2, contract='fixed_safety', risk='high',
           cards=('entry.stay_overstay.stay-overstay',)),
    # A request the gate turns down (#2661): the answer is the reviewed sentence and nothing else; no model call.
    Intent('decline', 'fixed_only', contract='fixed_safety', risk='high'),
    # Remember, change, forget, "don't note this" / "what do you remember about me": code does it and reports the real
    # result. Neither row has keywords here: which messages are memory instructions is decided by the memory line's own
    # recogniser (ports.memory_intent, #2660), tested there on both sides, and only for a message that is nothing else.
    Intent('memory_command', 'program'),
    Intent('memory_query', 'program'),
    # Greeting and "who are you": the approved fixed replies of the old chain.
    Intent('about_lio', 'program'),
    # Recognised by lio_entry_rules.entry_question and by nothing else; the entry-rules card is the only source of the
    # conclusion. No keyword here narrows it: "my visa expired, can I still enter?" is an entry question, and words
    # cannot tell it from an overstay (review of #2766). A high-risk row errs towards carrying the card.
    Intent('entry_policy', 'model', needs=('nationality',), pack='entry-policy', tools=('fact', 'visitor_fact'),
           step_limit=2, contract='policy', risk='high'),
    # Planning and changing a trip stay on the old chain until #2644 gives the new one a trip object. Kept broad on
    # purpose: a message sent back by mistake is answered as it is today, one kept by mistake changes no trip.
    Intent('trip_plan', 'legacy', patterns=_p(
        r'规划|行程|攻略|计划|安排|日程|保存|存到|存入|换成|替换|撤销|排一下',
        r'排个(?:路线|顺序|游玩顺序|玩法)',  # not bare 排个: 故宫要排个队吗 is not a plan (#2688 P2-b, #3038 review)
        r'[0-9一二三四五六七八九十两]+\s*(?:天|日)(?:游|的|行)?|第\s*[0-9一二三四五六七八九十两]+\s*天',
        r'\b(?:itinerary|plan(?:ning)?|schedule|save (?:it|this|that|the)|\d+[- ]days?|undo|(?:my|our|the) trip)\b',
        r'\bday (?:one|two|three|four|five|six|seven|\d+)\b|\b(?:one|two|three|four|five|six|seven|\d+)(?: \w+)? days? in\b',
        r'\bput (?:a|the|my) trip together\b|\b(?:replace|swap|switch)\b[^.?!]{0,60}\b(?:with|for|to)\b',
        r'\b(?:reiseplan|reiseroute|tagesplan|\d+[- ]tage(?:-reise)?|tag \d+|meine reise|reise planen)\b',
        r'\b(?:itinéraire|itineraire|planifier (?:un|mon|notre) voyage|programme de \d+ jours|jour \d+)\b',
        r'\b(?:itinerario|planificar (?:un|mi|nuestro) viaje|ruta de \d+ d[ií]as|d[ií]a \d+)\b',
        r'旅程|日程(?:を組|を作|案)|旅行プラン|[0-9０-９]+日(?:間|目)の?(?:旅|プラン|予定|モデルコース)',
        r'여행\s*일정|일정\s*짜|코스\s*추천|[0-9]+박\s*[0-9]+일|[0-9]+일\s*(?:일정|여행|코스)',
        r'(?<![а-я])(?:маршрут(?:\s+поездк\w*)?|спланиру\w*\s+поездк\w*|план\s+поездк\w*|поездк\w*\s+на\s+\d+\s+дн\w*|день\s+\d+)(?![а-я])'),
        unless=_p(
            r'计划生育',
            # P07: currency conversions (single-target "换成日元"/"帮我换成日元"/"换成人民币怎么算",
            # colloquial/symbol amounts "把100块换成日元"/"Swap $100 for yuan"/"Replace $100 with yen",
            # and currency pairs with modifiers "把美元现金换成人民币"/"Swap my dollars for yuan")
            # without explicit itinerary/planning cues belong to general/convert_currency, never trip_plan.
            r'^(?!.*(?:规划|行程|攻略|计划|安排|日程|第\s*[0-9一二三四五六七八九十两]+\s*天|'
            r'\bitinerary\b|\bplan(?:ning)?\b|\bschedule\b|'
            r'\bday\s+(?:one|two|three|four|five|six|seven|\d+)\b|\btrip\b))'
            r'.*(?:'
            r'(?:换成|换为|兑换成?|折合|转成|换算成?)\s*(?:人民币|美元|美金|美刀|欧元|英镑|日元|日币|港币|港元|韩元|韩币|台币|新台币|澳元|澳币|加元|加币|新币|新加坡元|瑞郎|瑞士法郎|泰铢|林吉特|马币|卢布|纽币|澳门元|外币|外汇)'
            r'|(?:(?:人民币|美元|美金|美刀|欧元|英镑|日元|日币|港币|港元|韩元|韩币|台币|新台币|澳元|澳币|加元|加币|新币|新加坡元|瑞郎|瑞士法郎|泰铢|林吉特|马币|卢布|纽币|澳门元|外币|外汇)(?:现金|现钞|零钱|纸币)?|[$€£¥₩₽]\s*\d[\d,.]*|\d[\d,.]*\s*(?:[$€£¥₩₽]|块钱?|元))\s*(?:换成|换为|兑换成?|折合|等于|转成|改为|换算成?)\s*(?:人民币|美元|美金|美刀|欧元|英镑|日元|日币|港币|港元|韩元|韩币|台币|新台币|澳元|澳币|加元|加币|新币|新加坡元|瑞郎|瑞士法郎|泰铢|林吉特|马币|卢布|纽币|澳门元|外币|外汇|[$€£¥₩₽]\s*\d[\d,.]*|\d[\d,.]*\s*(?:[$€£¥₩₽]|块钱?|元))'
            r'|(?:(?<![a-z])(?:us\s+dollars?|dollars?|bucks?|usd|chinese\s+yuan|yuan|rmb|cny|renminbi|euros?|eur|pounds?(?:\s+sterling)?|gbp|yen|jpy|hkd|twd|krw|won|sgd|aud|cad|chf|thb|myr|rub|nzd|mop)(?![a-z])|[$€£¥₩₽]\s*\d[\d,.]*|\d[\d,.]*\s*[$€£¥₩₽])(?:\s+(?:in\s+)?(?:cash|bills|notes))?\s*(?:for|to|into|in|with)\s*(?:(?<![a-z])(?:us\s+dollars?|dollars?|bucks?|usd|chinese\s+yuan|yuan|rmb|cny|renminbi|euros?|eur|pounds?(?:\s+sterling)?|gbp|yen|jpy|hkd|twd|krw|won|sgd|aud|cad|chf|thb|myr|rub|nzd|mop)(?![a-z])|[$€£¥₩₽]\s*\d[\d,.]*|\d[\d,.]*\s*[$€£¥₩₽])'
            r')',
        )),
    Intent('city_transport', 'model', patterns=_p(
        r'怎么(?:去|到|走|坐)|地铁|公交|打车|出租车|网约车|滴滴|机场(?:到|去)|到机场|去机场|坐车|找路|司机',
        r'\bhow (?:do|can|should) (?:i|we) get (?:to|from|there|around|back|a (?:taxi|cab|ride))\b',
        r'\b(?:metro|subway|taxi|cab|didi|bus|directions)\b|\bdriver\b(?![’\']s licen)|\bget(?:ting)? around\b',
        r'\b(?:from|to) (?:the |[A-Z]\w+ )?airport\b|\bfastest way (?:from|to)\b',
        r'\b(?:u-bahn|s-bahn|straßenbahn|wegbeschreibung|zum flughafen|vom flughafen|wie komme ich)\b',
        r'\b(?:métro|comment aller [àa]|itinéraire en|depuis l[\'’]aéroport|vers l[\'’]aéroport|chauffeur)\b',
        r'\b(?:cómo llegar|como llegar|desde el aeropuerto|al aeropuerto|autobús|autobus|taxista)\b',
        r'地下鉄|タクシー|バス|空港から|空港まで|行き方|乗り方|アクセス',
        r'지하철|택시|버스|공항에서|공항까지|가는\s*법|어떻게\s*가',
        r'(?<![а-я])(?:метро|такси|автобус\w*|как\s+добраться|как\s+доехать|из\s+аэропорта|в\s+аэропорт|водител\w*)(?![а-я])'),
        tools=('place_search', 'place_detail', 'place_route', 'visitor_fact', 'convert_currency'),
        step_limit=4, contract='how_to_get_there'),
    Intent('payment', 'model', patterns=_p(
        r'支付宝|微信支付|付款|支付|现金|刷卡|信用卡|绑卡|换钱|取现',
        r'\b(?:alipay|wechat pay|pay(?:ing|ment)?|cash|credit card|debit card|bank card|atm|mastercard)\b',
        r'\b(?:link(?:ing)?|add(?:ing)?|bind(?:ing)?) (?:a|my|the) card\b',
        r'\b(?:bezahlen|zahlung|bargeld|kreditkarte|bankkarte|geldautomat)\b',
        r'\b(?:payer|paiement|espèces|especes|carte bancaire|carte de crédit|distributeur)\b',
        r'\b(?:pagar|pago|efectivo|tarjeta de cr[eé]dito|cajero autom[aá]tico)\b',
        r'支払い|決済|クレジットカード|現金|アリペイ|ウィーチャットペイ|両替',
        r'결제|알리페이|위챗페이|신용카드|현금|카드\s*등록|환전',
        r'(?<![а-я])(?:оплат\w*|платить|наличн\w*|банковск\w*\s+карт\w*|кредитн\w*\s+карт\w*|банкомат\w*)(?![а-я])'),
        unless=_p(
            # P07: currency conversion mentioning 现金/cash (e.g. "把美元现金换成人民币") belongs to
            # general/convert_currency when there is no payment-method/ATM/tipping question.
            r'^(?!.*(?:支付宝|微信支付|付款|支付|刷卡|信用卡|绑卡|取现|小费|'
            r'\balipay\b|\bwechat\b|\bpay(?:ing|ment)?\b|\bcard\b|\batm\b|\btip(?:ping)?\b))'
            r'.*(?:(?:人民币|美元|美金|美刀|欧元|英镑|日元|日币|港币|港元|韩元|韩币|台币|新台币|澳元|澳币|加元|加币|新币|新加坡元|瑞郎|瑞士法郎|泰铢|林吉特|马币|卢布|纽币|澳门元|外币|外汇)(?:现金|现钞|零钱|纸币)?\s*(?:换成|换为|兑换成?|折合|等于|转成|改为|换算成?)\s*(?:人民币|美元|美金|美刀|欧元|英镑|日元|日币|港币|港元|韩元|韩币|台币|新台币|澳元|澳币|加元|加币|新币|新加坡元|瑞郎|瑞士法郎|泰铢|林吉特|马币|卢布|纽币|澳门元|外币|外汇)|'
            r'(?:(?<![a-z])(?:us\s+dollars?|dollars?|bucks?|usd|chinese\s+yuan|yuan|rmb|cny|renminbi|euros?|eur|pounds?(?:\s+sterling)?|gbp|yen|jpy|hkd|twd|krw|won|sgd|aud|cad|chf|thb|myr|rub|nzd|mop)(?![a-z])|[$€£¥₩₽]\s*\d[\d,.]*|\d[\d,.]*\s*[$€£¥₩₽])\s+(?:in\s+)?cash\s+(?:for|to|into|in|with)\s+(?:(?:us\s+dollars?|dollars?|bucks?|usd|chinese\s+yuan|yuan|rmb|cny|renminbi|euros?|eur|pounds?(?:\s+sterling)?|gbp|yen|jpy|hkd|twd|krw|won|sgd|aud|cad|chf|thb|myr|rub|nzd|mop)(?![a-z])|[$€£¥₩₽]\s*\d[\d,.]*|\d[\d,.]*\s*[$€£¥₩₽]))',
        ),
        tools=('visitor_fact', 'convert_currency'), step_limit=2),
    Intent('food', 'model', patterns=_p(
        r'吃|餐厅|饭店|小吃|菜单|点菜|素食|清真|忌口|辣不辣|太辣|不辣|微辣',
        r'\b(?:eat|food|restaurants?|menu|breakfast|lunch|dinner|vegetarian|vegan|halal|spicy|dish(?:es)?)\b',
        r'\b(?:essen|speisekarte|frühstück|mittagessen|abendessen|vegetarisch|scharf|gerichte?)\b',
        r'\b(?:manger|nourriture|repas|petit-déjeuner|déjeuner|dîner|végétarien|épicé|plats?)\b',
        r'\b(?:comer|comida|desayuno|almuerzo|cena|vegetariano|picante|platos?)\b',
        r'レストラン|食事|メニュー|注文|ベジタリアン|ハラール|辛い|朝食|昼食|夕食|グルメ',
        r'식당|맛집|음식|메뉴|주문|채식|할랄|매운|아침|점심|저녁',
        r'(?<![а-я])(?:ресторан\w*|поесть|еда|меню|завтрак\w*|обед\w*|ужин\w*|вегетариан\w*|халяль\w*|остр\w*\s+блюд\w*)(?![а-я])'),
        unless=_p(r'吃惊|吃力|吃亏'),
        tools=('place_search', 'place_detail', 'visitor_fact', 'convert_currency'), step_limit=3),
    Intent('weather', 'model', patterns=_p(
        r'天气|下雨|气温|冷不冷|热不热',
        r'\b(?:weather|rain(?:ing|y)?|temperature|forecast)\b',
        r'\b(?:is|will) it (?:going to )?(?:be )?(?:hot(?! pot)|cold|warm|humid|windy|snow\w*)\b',
        r'\b(?:wetter|wettervorhersage|regen|regnet|temperatur)\b',
        r'\b(?:météo|meteo|pluie|pleut|température|prévisions)\b',
        r'\b(?:clima|tiempo|lluvia|llueve|temperatura|pron[oó]stico)\b',
        r'天気|天気予報|気温|雨が?降|寒い|暑い',
        r'날씨|일기예보|기온|비가?\s*오|추워|더워',
        r'(?<![а-я])(?:погод\w*|прогноз\s+погод\w*|дожд\w*|температур\w*)(?![а-я])'),
           # "If it rains, which museum near People's Square?" routes here: places are looked up, not recalled (E2's
           # real-model run of 12-10, #2687; M4M5's routing check).
           tools=('weather', 'place_search', 'place_detail'), step_limit=2),
    # Everything else, and any message that fits more than one of the rows above: no pack, every tool, never
    # "out of scope".
    # The optional tools (convert_currency, #2735 F3-c) are allowed here; the model sees one only while its switch is on.
    Intent('general', 'model', tools=TOOL_NAMES + OPTIONAL_NAMES + F3_NAMES + TRANSIT_NAMES, step_limit=4),
)
BY_KEY = {intent.key: intent for intent in INTENTS}
GENERAL = BY_KEY['general']
# Closed enum of intents the lightweight classifier (`Ports.classify`, #2688) may output.
CLASSIFIABLE_KEYS = tuple(intent.key for intent in INTENTS if intent.channel == 'model')
# Single source of truth for intent -> thinking effort / budget tier (#2639 item 6, #2688).
BUDGET_TIERS = MappingProxyType({'low': 'fast', 'high': 'balanced', 'max': 'deep'})


@dataclass(frozen=True)
class ThinkingSpec:
    effort: str
    budget_tier: str
    step_limit: int


THINKING_SPECS = MappingProxyType({
    intent.key: ThinkingSpec(intent.effort, BUDGET_TIERS[intent.effort], intent.step_limit)
    for intent in INTENTS
})


def thinking_spec(intent_key: str) -> ThinkingSpec:
    """Return the configured thinking effort and budget tier for `intent_key`, defaulting to `general`."""
    return THINKING_SPECS.get(intent_key, THINKING_SPECS[GENERAL.key])


def thinking_level(intent_key: str) -> str:
    """Return the configured thinking effort (`low` | `high` | `max`) for `intent_key`."""
    return thinking_spec(intent_key).effort

# #2644: what the trip_plan row becomes for a change to a saved trip while the host offers edit_trip. Not a row of the
# table: nothing recognises it by itself, the light classifier cannot pick it, and without the host's say it does not exist.
EDIT_TRIP = 'edit_trip'
TRIP_EDIT = Intent('trip_edit', 'model', tools=(EDIT_TRIP,), step_limit=3)

# #3587 Milestone A: what new trip_plan turns become while CJ_LIO_HARNESS_TRIP_PLAN=1 (off keeps trip_plan on legacy
# and leaves INTENTS / TABLE_VERSION / CLASSIFIABLE_KEYS unchanged).
# - trip_compare_decide: city/hotel/restaurant comparison & choice (wired to decision.py + pick_choice).
# - trip_draft_plan: confirmable ADR-0014 draft preview (no silent DB write, never claims saved).
_TRIP_HARNESS_TOOLS = ('place_search', 'place_detail', 'place_route', 'weather', 'visitor_fact', 'convert_currency')
TRIP_COMPARE_DECIDE = Intent(
    'trip_compare_decide', 'model',
    pack='trip-plan',
    tools=_TRIP_HARNESS_TOOLS,
    step_limit=4,
    effort='high',
    contract='plain',
    risk='low',
)
TRIP_DRAFT_PLAN = Intent(
    'trip_draft_plan', 'model',
    pack='trip-plan',
    tools=_TRIP_HARNESS_TOOLS,
    step_limit=4,
    effort='high',
    contract='plain',
    risk='low',
)
HARNESS_TRIP_INTENTS = (TRIP_COMPARE_DECIDE, TRIP_DRAFT_PLAN)
HARNESS_TRIP_BY_KEY = {intent.key: intent for intent in HARNESS_TRIP_INTENTS}
HARNESS_TRIP_KEYS = tuple(intent.key for intent in HARNESS_TRIP_INTENTS)
_TRIP_COMPARE_PATTERNS = _p(
    r'对比|哪个比较|哪家比较|二选一|选哪个|选哪家|哪个好|哪家好|更适合|更推荐|还是选|还是去|还是住|'
    r'比较(?!(?:喜欢|想|爱|倾向|偏好|怕|在意|关注|注重|看重|适合|方便|安静|便宜|贵|近|远|宽松|紧凑|轻松|慢|快|'
    r'少|多|大|小|新|旧|好(?!坏)|累|饿|冷|热|忙|急|早|晚|高|低|深|浅|长|短|重|轻|干净|舒服|舒适|实用|地道|'
    r'出名|有名|热门|冷门|小众|清淡|辣|甜|咸|酸|淡|浓|软|硬|安全|合理|划算|实惠|经济|灵活|自由|充裕|充足|'
    r'紧张|赶|靠谱|推荐|满意|合适|明显|容易|简单|复杂|难|烦|麻烦|担心|敏感|熟悉|了解|清楚|重要|特别|典型|'
    r'常见|一般|普通|不错|棒|赞|稳|值|值得|难忘|有意思|有趣|漂亮|好看|好吃|好玩|好住|好逛))',
    r'\b(?:compare|comparison|vs\.?|pick between|choose between|better between|'
    r'which (?:one|city|hotel|restaurant|area|stay))\b',
    r'\b(?:vergleichen|vergleich|welches? (?:stadt|hotel|restaurant|viertel)|oder lieber)\b',
    r'\b(?:comparer|comparaison|choisir entre|lequel|laquelle|quelle ville|quel hôtel)\b',
    r'\b(?:comparar|comparación|elegir entre|cuál es mejor|qué ciudad|qué hotel)\b',
    r'比較|どっちがいい|どちらがいい|どちらがおすすめ|どっちがおすすめ',
    r'비교|어디가\s*더\s*좋|어느\s*쪽이\s*좋|둘\s*중\s*어디',
    r'(?<![а-я])(?:сравнить|сравнение|что\s+лучше|какой\s+город\s+лучше|выбрать\s+между)(?![а-я])',
)


def trip_plan_route_key(text):
    """Split a trip_plan turn into 'trip_compare_decide' vs 'trip_draft_plan' (single regex table in intents.py)."""
    if any(pattern.search(text or '') for pattern in _TRIP_COMPARE_PATTERNS):
        return TRIP_COMPARE_DECIDE.key
    return TRIP_DRAFT_PLAN.key


def classifiable_keys(*, include_trip_harness=False):
    """Return closed-enum intent keys allowed for `Ports.classify` (adds harness trip intents only when opted in)."""
    if not include_trip_harness:
        return CLASSIFIABLE_KEYS
    return (*CLASSIFIABLE_KEYS[:-1], *HARNESS_TRIP_KEYS, GENERAL.key)


def lookup_intent(key, *, include_trip_harness=False):
    """Look up an intent row by key, including `HARNESS_TRIP_BY_KEY` only when `include_trip_harness=True`."""
    if key in BY_KEY:
        return BY_KEY[key]
    if include_trip_harness and key in HARNESS_TRIP_BY_KEY:
        return HARNESS_TRIP_BY_KEY[key]
    return None


def editable(request, state, gate):
    """Whether a message the trip_plan row matched may be answered with edit_trip. Only after the safety gate found
    nothing at all, and only when section 4 shows a saved Trip the handles can point into."""
    return (gate.risk is None and not gate.keys and not gate.notice and state.stretch is not None
            and state.trip is not None and state.trip.version is not None)


def _validate_row(intent, packs, card_key, max_key, efforts, max_cards):
    if (intent.channel not in CHANNELS or intent.contract not in CONTRACTS
            or 'traveler' not in contracts.CONTRACTS.get(intent.contract, {})
            or intent.effort not in efforts
            or not 1 <= intent.step_limit <= 8 or len(intent.aux_packs) > 2
            or any(key not in packs for key in (*((intent.pack,) if intent.pack else ()), *intent.aux_packs))
            or any(tool not in TOOL_NAMES + OPTIONAL_NAMES + F3_NAMES + TRANSIT_NAMES for tool in intent.tools)
            or intent.channel in ('program', 'legacy', 'fixed_only') and (intent.pack or intent.tools or intent.cards)
            # A string here would be read letter by letter and no card found; more than a turn carries would be dropped.
            or not isinstance(intent.cards, tuple) or len(intent.cards) > max_cards or len(set(intent.cards)) != len(intent.cards)
            or any(not isinstance(key, str) or len(key) > max_key or card_key.fullmatch(key) is None for key in intent.cards)):
        raise ValueError('intent row: ' + intent.key)


def validate(intents=INTENTS, packs=None):
    """The table is checked once at import: a row that names a missing pack, tool or contract never ships."""
    if packs is None:
        from .packs import PACKS as packs
    # The key's form is the fact line's own rule (two to four segments). That each named card exists is a test, not an
    # import check: the catalogue is data, and a worker must start without it.
    from cj_fact.card_keys import KEY as card_key, MAX_KEY
    from .data import EFFORTS
    from .facts import MAX_CARDS
    keys = [intent.key for intent in intents]
    if len(set(keys)) != len(keys) or keys[-1] != 'general':
        raise ValueError('intent keys')
    if set(BUDGET_TIERS) != set(EFFORTS):
        raise ValueError('budget tiers')
    classifiable = [intent.key for intent in intents if intent.channel == 'model']
    if not classifiable or classifiable[-1] != 'general':
        raise ValueError('classifiable intents')
    for intent in intents:
        _validate_row(intent, packs, card_key, MAX_KEY, EFFORTS, MAX_CARDS)
    if intents is INTENTS:
        if len(set(HARNESS_TRIP_KEYS) & set(keys)) != 0:
            raise ValueError('harness trip intent keys collide with INTENTS')
        for intent in HARNESS_TRIP_INTENTS:
            _validate_row(intent, packs, card_key, MAX_KEY, EFFORTS, MAX_CARDS)


validate()
