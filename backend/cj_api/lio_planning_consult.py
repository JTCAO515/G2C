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
import unicodedata

from .i18n_locales import enabled_locales
from .lio_practical_question import _LANDMARKS, _named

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


_ZH_FOOD_PLACE = r'(?:餐厅|饭店|火锅店|餐馆|馆子)'
_ZH_STAY_PLACE = r'(?:酒店|宾馆|民宿)'
_ZH_VISIT_PLACE = r'(?:景点|地方|公园|博物馆|景区|动物园)'

# #2807: what lets a turn through. A request form anywhere keeps it in the plan flow, even with a question word.
# English words are delimited by (?<![a-z]) / (?![a-z]) rather than \b, so they also count next to Chinese characters
# (\b does not fire between a Chinese character and a Latin letter). Curly apostrophes are straightened first.
_REQUEST = re.compile(
    r'把|将.{0,10}(?:放|挪|换|改|安|排)|挪|放在|放到|安在|排在|多玩|多待|多呆|多住|多去|都去|少去|少玩|别去|不太想|不想|想去|想看|想玩|想要|'
    r'我们想|我想|我要|我们要|我们|咱们|算了|休息|晚点|早点|晚一点|早一点|只玩|只去|半天|一整天|整个上午|整个下午|整天|'
    r'能不能别|可不可以不|可以不去|能不去|帮我|给我|砍|删|替换|保留|缩短|压缩|延长|合并|改天|推迟|延后|提前出发|顺路|'
    r'比较好|更好|更值得|值得加|有没有必要|有没有可能|有没有办法|哪天|哪一天|出发|'
    r'再来|再去|还有别的|别的景点|其他景点|推荐|建议|怎么玩|玩几天|待几天|呆几天|几天合适|先去|后去|最后|第一站|'
    r'比较(?:省时间|快|好|方便|合适)|最快|最省时间|最方便|跳过|'
    r'几点(?:去|到(?!几点|站)|进|入|回|吃|逛|爬|玩|看|排|集合)|'
    r'去哪(?:家|里(?!买|订|购|取|换|寄|存|办|坐|乘|打|找|看病|上|充|退)|'
    r'儿(?!买|订|购|取|换|寄|存|办|坐|乘|打|找|看病|上|充|退)|'
    r'(?!买|订|购|取|换|寄|存|办|坐|乘|打|找|看病|上|充|退|里|儿))|'
    rf'(?:找|挑|选)(?:一?家|个).{{0,6}}(?:{_ZH_FOOD_PLACE}|{_ZH_STAY_PLACE}|景点)|'
    rf'(?:哪家|哪个)(?:{_ZH_FOOD_PLACE}|{_ZH_STAY_PLACE})|'
    rf'(?:去|看|逛|换).{{0,4}}(?:别的|其他).{{0,4}}(?:{_ZH_VISIT_PLACE}|{_ZH_FOOD_PLACE}|{_ZH_STAY_PLACE})|'
    rf'(?:去|逛|换|改去|换成).{{0,4}}免费的?{_ZH_VISIT_PLACE}|'
    rf'(?:有哪些|有什么|推荐).{{0,6}}(?:便宜的?|性价比高|好玩|值得去|不错).{{0,4}}(?:{_ZH_STAY_PLACE}|{_ZH_FOOD_PLACE}|{_ZH_VISIT_PLACE})|'
    r'(?:附近|这里|哪里).{0,6}(?:好吃又便宜|便宜又好吃)|'
    r'(?:住|订|定)(?:哪|这家|那家)|'
    r'(?:早饭|早餐|午饭|午餐|中饭|晚饭|晚餐|夜宵|早上|中午|晚上|今晚)吃(?:什么|啥)|'
    r'(?:先|再|改|换|不如)(?:去|吃)(?:餐厅|吃饭|火锅|川菜|早饭|午饭|晚饭)|'
    r'(?:去逛|逛(?!.{0,8}(?:需要|要|多少|门票|预约|排队|开门|开放|关门|闭馆)))(?:动物园|公园|博物馆|景点|景区)|'
    r'去(?:动物园|公园|博物馆)玩(?!.{0,8}(?:需要|要|多少|门票|预约|排队|开门|开放|关门|闭馆))|'
    r'吃辣的还是|还是(?:去|吃|坐|打车|住|订|选)|'
    r'还(?:去|逛|玩|爬)|去不去|不用去|就不去|'
    r'(?:如果|要是|.{1,8}的话)(?!.{0,12}(?:怎么去|多少钱|要多久|多久|需要|要带|带什么|开门|开放|关门|闭馆|安全|冷不冷|热不热))'
    r'.{0,12}(?:(?<!怎么)去|逛|玩|换|改|算了|不去)|'
    r'(?:一?开门|开馆|关门|闭馆).{0,4}(?:就|的时候).{0,6}(?:去|进|逛|玩)|'
    r'(?:玩|逛).{0,4}(?:[一二两三四五六七八九十\d]+个?小时)|'
    r'(?:预约|订|定)(?:周[一二三四五六日天]|明天|后天|上午|下午|晚上|.{0,4}场次|这家|那家)|'
    r'(?:门口|几点|在哪|哪里).{0,4}集合|集合(?:行吗|行不行|好吗|好不好|吗)|'
    r'要买(?:[两三四五六七八九十\d]+天)|'
    r"(?<![a-z])(?:let'?s|let us|we|we'd|we'll|we're|us|our|ours|i'd|i want|i would|prefer\w*|as well|also|too|"
    r'shorten\w*|lengthen\w*|leave out|stay(?:ing)? longer|start (?:later|earlier)|first|last|next|recommend\w*|suggest\w*|'
    r'please|make it|put|more|less|possible|ok|okay|alright|have to|has to|need to go|any way|anyway|room for|which day|'
    r'better|best|worth|ditch|switch|postpone|delay|enough|both|order|sleep in|on the way|have time|time for|full day|'
    r'half day|make sense|instead|rather|skip|cut|squeeze|fit|'
    r'(?:expensive|cost too much|visit|go to|do)\b.{0,24}free (?:park|museum|zoo|attraction|temple|place)|free and fun|'
    r"(?:where|what)(?:'s| is) a (?:good|cheap) (?:place|area|hotel|restaurant)|(?:good|cheap) (?:place|area) to (?:eat|stay)|"
    r'what if (?:it rains|it snows|the weather|(?:it|they|the [\w -]{1,24}) (?:is|are) closed)|'
    r'how many (?:days|nights|hours) (?:do|should|will) (?:i|we) (?:need|stay|spend)|'
    r'(?:stay|spend) (?:for )?(?:\d+|a|one|two|three|four|five|six|seven) (?:hours?|days?|nights?)|'
    r'(?:go to|visit) .{1,40} for (?:\d+|one|two|three|four|five|six|seven) hours?|'
    r'(?:book|reserve) (?:(?:\d+|two|three|four|five|six|seven) (?:days?|nights?|hours?)|'
    r'(?:a |the )?(?:(?:different|another|this|that) (?:hotel|room|restaurant|table)|'
    r'\d{1,2}(?::\d{2})?\s*(?:am|pm)\s+(?:table|room|hotel|flight|train\b(?! ticket))|flight|train\b(?! ticket))|'
    r'for (?:\d|tomorrow|tonight|today|monday|tuesday|wednesday|thursday|friday|saturday|sunday|morning|afternoon|evening|two|three|four))|'
    r'(?:eat (?:lunch|dinner|breakfast|supper|hotpot)|(?:can|could|should|may|where should) (?:i|we) '
    r'(?:have (?:lunch|dinner|breakfast|supper|hotpot)|eat at)|(?:stay|eat|dine|sleep) (?:at )?(?:another|a different))|'
    r'(?:what time|when) should i|where should i (?:eat|go|stay|visit|book|dine|sleep)|'
    r'which (?:hotel|restaurant|place|attraction|museum|park|zoo|day|one|city|area|time|slot|train|flight)\b[^?]{0,24} should i|'
    r'what should i (?:eat|do|visit|see|book|pick|choose|skip)|'
    r'should i (?:go|visit|eat|have|stay|spend|arrive|depart|leave|start|do|see|choose|pick|'
    r'(?:book|reserve) (?:a |the )?(?:hotel|room|table|restaurant|flight|train\b(?! ticket)|this|that|another|different|for )))(?![a-z])|'
    r'(?<![a-z])(?:can|could|would|shall|should|will) (?:we|you|it be)(?![a-z])',
    re.I)
_FACT_QUESTION = re.compile(
    r'几点|几号|多少钱|多少|多久|多长时间|多远|多大|怎么(?:去|走|坐|乘|买|付|办|用|订|约|预约|换|退|联系|叫|打车|过去|到|进)|'
    r'如何(?:去|走|买|付|办|用|预约)|在哪|哪里|哪儿|哪个|哪家|哪些|什么|啥|为什么|是不是|有没有|需不需要|要不要(?:预约|买票|门票|排队|带|现金|护照)|'
    r'需要.{0,12}吗|(?:预约|门票|排队|签证|现金|护照|身份证|开门|开放|关门|营业|闭馆|收费|免费|安全|冷|热|下雨|好吃|拥挤|人多|贵|便宜|'
    r'远|近|允许|能进|能带|能用|可以用|可以带|可以刷|能刷|支持|接受|收|能拍照|可以拍照|有WiFi|有wifi|有信号|能绑|可以绑|能喝|可以喝|'
    r'能吃|可以吃|叫车|办.{0,6}卡|适合.{0,12}).{0,10}吗|(冷|热|贵|远|近|难|累|挤|辣|安全|方便|好吃|好玩)不\1|'
    r'有.{0,8}(?:地方|厕所|洗手间|餐厅|吃的|商店|寄存|储物柜|充电).{0,4}吗|'
    r"^\W*(?:(?:hey|hi|hello|so|and|ok|okay|sorry)\W+)?(?:is|are|was|were|does|do|did|will|has|have)(?![a-z])|"
    r"(?<![a-z])(?:how much|how many|how long|how far|how do i|how can i|how to|what time|when (?:does|do|is|are)|"
    r"where (?:is|are|can i|do i)|what(?:'s| is| are| was)|which|why|is it|is there|are there|do i need|does it|should i|"
    r'any tips|can i (?:pay|use|bring|take photos|buy|get|enter|book|change money|withdraw|charge|drink|find|'
    r'take (?:a |the )?(?:plane|flight|train|bus|taxi|metro|subway)))(?![a-z])',
    re.I)
_QUESTION_END = re.compile(r'[吗呢][？?！!。.\s]*$|[？?]\s*$')

# #2830 review P2-C: a question form alone is not enough ("Is the museum a must?", "是不是去一个就够了"). The words must
# also name a fact a traveler looks up: hours, price, booking, payment, documents, getting there, safety, weather,
# what is allowed, food, facilities. Anything else stays in the plan flow.
_FACT_TOPIC = re.compile(
    r'几点|多少钱|票价|门票|收费|免费|开门|开放|关门|闭馆|营业|预约|排队|安全|天气|冷|热|下雨|下雪|穿什么|穿啥|好吃|吃什么|辣|'
    r'怎么(?:去|走|坐|乘|买|付|用|订|预约|打车|过去|到|进|换|退|联系|叫)|如何(?:去|走|买|付|用|预约)|多远|在哪|哪里(?:买|有|可以|能)|'
    r'支付|付款|付钱|现金|刷卡|支付宝|微信|银联|外国卡|外卡|信用卡|美元|护照|签证|身份证|证件|能带|可以带|能用|可以用|能喝|可以喝|能吃|可以吃|'
    r'拍照|wifi|WiFi|信号|电话卡|上网|厕所|洗手间|寄存|行李|退税|换钱|汇率|小费|插座|充电|'
    r'允许|适合|喂|人多|拥挤|贵|便宜|门口|入口|出口|停运|末班|首班|吃饭|餐厅|交通卡|银行卡|取钱|取现|ATM|atm|卫生间|人均|开吗|还开|爬多久|挤|英文|菜单|无障碍|轮椅|'
    r"(?<![a-z])(?:open\w*|clos\w*|hours|ticket\w*|price\w*|cost\w*|fee\w*|free|how much|what time|book\w*|reserv\w*|queue\w*|"
    r'safe\w*|weather|wear|cold|hot|rain\w*|snow\w*|pay\w*|cash|card\w*|alipay|wechat|passport\w*|visa\w*|id|bring|allowed|'
    r'photo\w*|wifi|sim|internet|toilet\w*|restroom\w*|bathroom\w*|luggage|'
    r'atm|get to|tip|tips|exchange|currency|dollars?|refund\w*|plug\w*|charg\w*|eat|food|spicy|drink\w*|'
    r'crowded|busy|expensive|cheap|entrance|exit|english|menu\w*|signs?|audio guides?|accessib\w*|wheelchair\w*|last (?:train|bus|metro|subway))(?![a-z])',
    re.I)

# A mode of travel can itself be the requested edit. Require a fact about it
# (including availability or journey time), not just the mode and a question mark.
_TRANSIT = re.compile(
    r'地铁|公交|打车|出租|叫车|高铁|火车|大巴|机场|缆车|索道|'
    r'(?<![a-z])(?:metro|subway|bus|buses|taxi\w*|train\w*|airport|flight\w*|planes?|didi)(?![a-z])', re.I)
_TRANSIT_DETAIL = re.compile(
    r'多久|多长时间|几号线|有没有|有(?:地铁|公交|高铁|火车|大巴|缆车|索道)吗|哪里|哪儿|'
    r'\b(?:how long|how far|how do i get|when|where|is there|are there|available|fare|runs?|running|stops?)\b', re.I)
_DIRECT_CONNECTION = re.compile(
    r'can i take (?:a |the )?(?:plane|flight|train|bus|taxi|metro|subway) to (?P<dest>.+)', re.I)
_MODE_EDIT = re.compile(r'改\s*(?:乘|坐|搭|骑|用|打|开)|换\s*(?:坐|搭|用)')

# Both halves must describe payment. Never drop an arbitrary "or ..." clause.
_EN_PAYMENT = r'(?:cash|alipay|wechat(?: pay)?|(?:credit )?cards?)'
_ZH_PAYMENT = r'(?:现金|支付宝|微信|刷卡|信用卡)'
_PAYMENT_QUESTION = re.compile(
    rf'(?:do i need|can i (?:use|pay (?:by|with))) {_EN_PAYMENT}|'
    rf'(?:需要|要用|必须用|能用|可以用){_ZH_PAYMENT}吗?', re.I)
_PAYMENT_CHOICE = re.compile(
    rf'or (?:is|are) {_EN_PAYMENT} (?:fine|accepted|enough|allowed|usable)|'
    rf'还是(?:能|可以)?用?{_ZH_PAYMENT}(?:支付|付款)?[吗呢]?', re.I)

# Keep punctuation inside dates, prices and times (2026.12.20, May 1, 2027, 1,200.50, 06:30).
_CLAUSE_END = re.compile(r'[？?。！!；;，、—…\r\n]+|(?<!\d)[.,:：]|[.:：](?!\d)|,(?!(?:\d{3}| \d{4})(?!\d))')
_GREETING = re.compile(r'^\s*(?:你好|您好|嗨|请问|hey|hi|hello)\s*[,，:：]', re.I)

# Bind the proposed change to the traveller's action within one clause.
# A timetable change or a time condition on admission is not a visit edit.
_EN_OBJECT = r'(?:(?!(?:in|for|with(?:out)?|at|on|by|before|after)\b)[\w-]+ ){1,4}'
_HOURS_ANCHOR = r'(?:开门|关门|开馆|闭馆|开放)[之以]?[前后]'
_VISIT_EDIT = re.compile(
    rf'改\s*去|改在{_HOURS_ANCHOR}(?![^？?。！!，,]{{0,8}}(?:买|订|购|预约|取|换票))|(?:改在|调到|推后).{{0,24}}(?:去|参观|到达|入园)|'
    rf'{_HOURS_ANCHOR}(?:[半一二两三四五六七八九十\d]+(?:个?小时|分钟))?'
    r'(?:再|就|才)?(?:过去|去|到达?|参观|入园)(?:可以|行不行|行|好)?[吗呢吧]?$|'
    rf'\b(?:can|could|should|may) i (?:visit (?!(?:free of charge|for free)\b)(?:{_EN_OBJECT})?|'
    rf'(?:arrive|depart|go|come|leave) (?:(?:to|at) (?:the )?(?:[\w\'-]+ ){{1,4}}|there )?)'
    rf'(?:(?:just |(?:an?|one|two|\d+) (?:hours?|minutes?) )?(?:before|after) (?:opening|closing)(?: time)?|'
    rf'(?:when|after|before) (?:it|they|the [\w -]{{1,24}}) (?:opens?|closes?))$', re.I)
_VISIT_TIME_EDIT = re.compile(r'(?:参观|游览|到访|入园|游玩)时间[^？?。！!，,]{0,6}(?:改在|改到|调到|调整到|推后|提前|换到)')
# Replacing where to eat or stay is a change to the plan, even next to a price question.
_SWAP_PLACE = re.compile(
    rf'(?:换|改)(?:成|到|去)?(?:[这那哪]?[一家]?|另一家?|别的|其他|室内的?|个)?'
    rf'(?:{_ZH_FOOD_PLACE}|{_ZH_STAY_PLACE}|景点|地方)')
# "and then" is one connective: split on "and" and "then" apart and an empty clause is left between them.
_JOIN = re.compile(r'\b(?:and (?:then|still)|but still|or (?:should|can|could|may) i|and|or|but|then)\b|另外|并且|以及', re.I)

# Parse complete service questions, not isolated words such as "direct",
# "transfer", "route" or "schedule". A destination slot cannot absorb an edit.
_ZH_MODE = r'(?:地铁|公交车?|高铁|火车|大巴|缆车|索道)'
_EN_MODE = r'(?:metro|subway|bus|train|flight|cable car)'
_LINE = rf'(?:坐|乘坐?)?{_ZH_MODE}'
# A conjunction by itself does not split a factual question. Only a complete
# request to go somewhere or take a mode of transport needs its own veto.
_TRAVEL_ACTION = re.compile(
    rf'(?:能不能|能|可否|可以|需要|要|是否)(?:改|换)?(?:(?:乘坐?|坐|搭){_ZH_MODE}|打车)[吗呢]?|'
    rf'(?:can|could|may|should) i (?:take|ride|travel by|go by) (?:a |the )?(?:{_EN_MODE}|taxi|plane)', re.I)
# Paying and carrying describe the ride. "Use" and "take" can introduce
# another ride, so require their object to identify payment or baggage.
# Paying only names how, or for which fare. "Pay a visit", "pay for the train" start another journey.
_PAY_HOW = rf'(?:{_EN_PAYMENT}|(?:(?:a|an|my|the) )?(?:(?:foreign|international|credit|debit|visa|bank|mastercard) )*cards?|(?:my )?phone|(?:the )?app|(?:a )?qr code|contactless|apple pay|google pay|unionpay|debit card|visa|mastercard|master card|amex|rmb|yuan|renminbi|coins?|(?:a |an |my )?(?:\d+ )?(?:yuan|rmb) notes?|small change|(?:a )?transit card)'
_PAY_PREP = r'(?:by|in|with|using)'
# "cash or by card", "my phone or cash": each alternative may carry its own preposition.
_PAY_HOWS = rf'{_PAY_HOW}(?: (?:/|or|and) (?:{_PAY_PREP} )?{_PAY_HOW})*'
# Where or to whom the fare is paid: "on the bus", "at the gate", "when I get off", "the driver".
_PAY_WHERE = (r'(?:on (?:the )?(?:bus|train|metro|subway|taxi|board)|at (?:the )?(?:gate|station|door|counter|exit|entrance)|'
              r'when i (?:get (?:on|off)|board|arrive)|upon arrival)')
_PAY_PHRASE = (rf'pay (?:(?:{_PAY_PREP} )?{_PAY_HOWS}|'
               rf'(?:for )?(?:(?:my|the|a) )?(?:ticket|fare|luggage|bags?)(?: {_PAY_PREP} {_PAY_HOWS})?(?: on board)?|'
               rf'(?:the )?(?:driver|conductor|cashier|attendant)(?: {_PAY_PREP} {_PAY_HOWS})?(?: {_PAY_WHERE})?|'
               r'for (?:\d+|two|three|four|five|six|my|the|all|both) (?:people|persons|adults|kids|children|of us|friends)|'
               r'for (?:my )?(?:kids|children|family|friends)|'
               rf'{_PAY_WHERE}(?: {_PAY_PREP} {_PAY_HOWS})?)'
               r'(?: (?:at|on|when|upon) (?:the |my |a )?\w+(?: \w+)?)?'
               rf'(?: {_PAY_WHERE})?')
_RIDE_CONDITION = re.compile(
    rf'(?:(?:can|could|may) i )?(?:(?:{_PAY_PHRASE}|(?:bring|carry) [\w -]{{1,64}})|'
    rf'use (?:my |a |the )?{_PAY_HOW}|take (?:my |a |the )?(?:luggage|bags?|baggage|suitcases?))|'
    r'(?:is|does|will|can|has) it [\w -]{1,64}', re.I)
# Other facts about the same ride (#3305): fare, duration, whether cards are accepted, booking, luggage. Each form is closed:
# none names a place or asks to go anywhere else, so none can change the plan. A new ride or visit is still its own request.
_RIDE_FACT = re.compile(
    r'(?:(?:also|just|still) )?(?:'
    r'how much (?:is|are|does|do|will) (?:the |a |an |my )?(?:fare|fares|ticket|tickets|ride|trip|journey|it|they|that|this)'
    r'(?: (?:cost|be))?(?: (?:per person|in total|one way|each|for (?:an? )?(?:adult|child|kid|person|student)))?|'
    r'how long (?:does|will|would) (?:it|the (?:ride|trip|journey)) take|'
    r'(?:is|are) (?:cards?|credit cards?|debit cards?|cash|alipay|wechat(?: pay)?|apple pay|visa|mastercard|unionpay|contactless|'
    r'mobile payments?|qr codes?) (?:accepted|allowed|ok(?:ay)?|fine|supported|enough)|'
    r'(?:can i )?(?:tap|swipe|scan) (?:my |a |the )?(?:card|phone|qr code|contactless)(?: to pay)?|'
    r'(?:can i )?(?:buy|get|purchase) (?:a |my |the )?tickets?(?: (?:on board|online|at the station|at the stop|from the driver|in advance|there))?|'
    r'do i need to (?:book|reserve|buy (?:a )?tickets?|pay|show (?:my )?(?:id|passport))(?: (?:in advance|first|ahead|beforehand|online))?|'
    r'(?:is|are) there (?:an? )?(?:extra |additional )?(?:fee|fees|charge|charges|surcharge|luggage fees?|discount|student discount)'
    r'(?: for (?:luggage|bags?|kids|children|students))?|'
    r'is it (?:open|running|available|operating)(?: (?:late|at night|on sundays|on weekends|all day|24 hours))?|'
    r'does it (?:run|operate|go)(?: (?:at night|late|on sundays|on weekends|every day|all day))?|'
    r'where (?:do|can) i (?:get on|board|buy (?:a |the )?tickets?|pay)|'
    r'when is the (?:last|first|next) (?:bus|train|metro|subway|one))', re.I)
_RIDE_FACT_ZH = re.compile(
    r'(?:(?:能|可以|是否能|能不能|可不可以)?(?:用|刷|拿)?(?:现金|支付宝|微信(?:支付)?|银联|信用卡|外卡|外国卡|卡|手机)(?:付款|支付|付|买票)?[吗呢]?|'
    r'(?:能|可以|能不能)?带(?:行李|大件行李|箱子|宠物|自行车|婴儿车|轮椅)[吗呢]?|'
    r'(?:大概|大约)?(?:要|需要|得)?(?:多少钱|多久|多长时间|几点)[吗呢]?|'
    r'(?:需要|要不要|用不用|需不需要)(?:提前)?(?:预约|订票|买票|买|订|排队)[吗呢]?)')
_DESTINATION = re.compile(
    r'(?:能不能|能|可否|可以|需要|要|是否)去([\u4e00-\u9fff]{1,16}?)[吗呢]?|'
    r"(?:can|could|may|should) i go to ([\w '-]{1,64})", re.I)
_SUBSTITUTION = re.compile(
    r"(?:should|can|could|may) i (do|visit|go to|see) ([\w '-]{1,64}) in place of ([\w '-]{1,64})", re.I)
# Asking which channel to use is not swapping one sight for another: both sides must be a channel.
_CHANNEL = re.compile(r'(?:the )?(?:ticket (?:office|window|counter|booth)|counter|desk|kiosk|(?:ticket )?machine|booth)', re.I)
_CHANNEL_ACT = re.compile(
    r'(?:the )?(?:app|website|phone)|(?:using|buying|booking|ordering|getting|reserving|paying)'
    r'(?: (?:it|them|tickets?|the tickets?|the app|the website|my phone))?'
    r'(?: (?:online|by phone|on the app|in the app|on the website|at the (?:window|counter|machine|office)))?', re.I)
_PAY_OR = re.compile(rf'\b({_PAY_HOW})\s+(?:or|and)\s+(?=(?:{_PAY_PREP} )?{_PAY_HOW}\b)', re.I)
_VENUE = re.compile(r'(?:景点|景区|公园|博物馆|餐厅|\b(?:museum|park|zoo|restaurant|attraction))$', re.I)


_SECOND_VISIT = re.compile(r"(?:(?:can|could|may|should) i )?(?:go to|visit) .+", re.I)


def _direct_connection(part):
    match = _DIRECT_CONNECTION.fullmatch(part)
    if not match:
        return False
    dest = match['dest'].strip()
    return _named(dest) or dest.casefold().removeprefix('the ') == 'airport'


def _changes_visit(part):
    if _VISIT_TIME_EDIT.search(part) or _SWAP_PLACE.search(part):
        return True
    part = _PAY_OR.sub(r'\1 / ', part)  # "pay by card or cash" is one question about paying
    actions = [action.strip() for action in _JOIN.split(part) if action.strip()]
    for index, action in enumerate(actions):
        if _VISIT_EDIT.search(action):
            return True
        if len(actions) > 1 and index > 0 and _SECOND_VISIT.fullmatch(action):
            return True
        # A leading ride can share a subject with a fare or access condition.
        # Require evidence in each continuation; a new ride is its own request.
        if len(actions) > 1 and _TRAVEL_ACTION.fullmatch(action):
            if index or not all((_RIDE_CONDITION.fullmatch(tail) and _FACT_TOPIC.search(tail))
                                or _RIDE_FACT.fullmatch(tail) or _RIDE_FACT_ZH.fullmatch(tail) for tail in actions[1:]):
                return True
        # The old destination can be an unfamiliar name or include a date.
        # Only "see" needs venue evidence to distinguish a display preference.
        replacement = _SUBSTITUTION.fullmatch(action)
        if replacement:
            verb, chosen, replaced = replacement.groups()
            if len(actions) == 1 and _CHANNEL.fullmatch(chosen.strip()) and _CHANNEL_ACT.fullmatch(replaced.strip()):
                pass
            elif verb.casefold() != 'see' or _named(chosen) or _VENUE.search(chosen):
                return True
        target = _DESTINATION.fullmatch(action) if len(actions) > 1 else None
        if target and all(_named(name) or _VENUE.search(name) for name in target.groups() if name):
            return True
    return False


_SERVICE_QUERY = re.compile(
    rf'(?:{_LINE}(?:(?:到|去)(?P<stop>[\u4e00-\u9fff]{{1,16}}?))?|'
    rf'(?:去|到)(?P<target>[\u4e00-\u9fff]{{1,16}}?)(?:{_LINE})?)'
    r'(?:(?:需不需要|要不要|用不用|是否需要)(?:换乘|转车|转乘)|'
    r'(?:需要|要|得)?(?:换乘|转车|转乘)[吗呢]|'
    r'(?:是否|可以|能|能不能)?直达(?P<end>[\u4e00-\u9fff]{0,16})[吗呢])|'
    rf'(?:(?:does|can) (?:the )?{_EN_MODE} (?:go|run) (?:direct(?:ly)?|straight|nonstop)|'
    rf'is (?:the )?{_EN_MODE} (?:direct|nonstop)|'
    rf'is there (?:a )?(?:direct )?{_EN_MODE}(?: route)?|'
    rf"(?:what is|what's) the {_EN_MODE} (?:schedule|route))"
    r"(?: to (?P<destination>[\w '-]{1,64}))?|"
    rf'(?:do i need to (?:transfer|change (?:trains|buses))|is a transfer required)(?: on the {_EN_MODE})?|'
    r'(?P<place>[\u4e00-\u9fff]{2,16}?)的?路线怎么走|'
    r'(?P<venue>[\u4e00-\u9fff]{2,16})?几点(?:开门|关门|开馆|闭馆)', re.I)

# Price and payment nouns can make otherwise ambiguous modifiers factual
# ("extra" modifies a charge; "change" acts on money, not the itinerary).
_COST_QUERY = re.compile(
    rf'(?:门票|车票|{_ZH_MODE}票)(?:可以|能)(?:改)?在(?:线|网|手机)上(?:买|订|购买)吗|'
    rf'(?:门票|票价|车票|打车|{_ZH_MODE})(?:具体|到底|大概)?(?:要)?多少钱|'
    rf'(?:(?:is there|do i pay) (?:an? )?)?extra (?:charge|fee|cost)(?: for (?:the )?(?:luggage|tickets?|{_EN_MODE}))?|'
    rf'do i need {_EN_PAYMENT} (?:instead of|or) {_EN_PAYMENT}|'
    r'(?:where can i|can i|how do i) (?:change|exchange) (?:money|cash|currency)(?: at the (?:airport|station|bank))?',
    re.I)


def _service_question(part):
    for clause in re.split(r'\band\b', part, flags=re.I):
        match = _SERVICE_QUERY.fullmatch(clause.strip())
        if not match:
            return False
        for place in match.groups():
            if place and not _named(place) and place.casefold().removeprefix('the ') not in ('机场', 'airport'):
                return False
    return True


# Fact questions that the request words would stop ("we", "next", "best", 出发). Each is the whole turn, so none can
# carry an edit beside it.
_WHOLE_FACT = re.compile(
    r"(?:高铁|动车|火车|大巴)几点(?:出发|发车)[吗呢]?[？?]?|"
    r"what(?:'s| is) the weather(?: like)? (?:next week|next month|this weekend)\??|"
    r"do (?:we|i) need (?:(?:our|my) )?(?:passports?|id) for the (?:high-speed train|train|flight)\??|"
    r"what(?:'s| is) the best way to get to (?-i:[A-Z][a-z]*)\??", re.I)


_I18N_KANA = re.compile(r'[\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff]')
_I18N_CYRILLIC = re.compile(r'[\u0400-\u04ff\u0500-\u052f]')
_I18N_HANGUL = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]')
_I18N_CLAUSE_SPLIT = re.compile(r'[？?。！!；;\r\n—…]+|,(?!\d{3}(?!\d))|、|，')

_I18N_CONSULT_RULES = {
    'ja': {
        'greeting': re.compile(r'^\s*(?:こんにちは|こんばんは|おはようございます|すみません|質問ですが)[、,，:：\s]*'),
        'conj_split': re.compile(r'(?:そして|それから|あと|また)'),
        'request': re.compile(
            r'旅程|行程|プラン|スケジュール|[0-9０-９一二三四五六七八九十百]+日目|初日|最終日|'
            r'変更|変え(?:て|たい|られ)|入れ替え|追加|加え(?:て|たい)|削除|外し(?:て|たい)|省(?:いて|く)|スキップ|キャンセル|保存|続け|'
            r'代わりに|もっと(?:ゆっくり|少なく|長く)|歩くの(?:を|が)少な|疲れる|詰め込|遅く出発|早く出発|延ばし|短縮|'
            r'おすすめ(?:の)?(?:レストラン|ホテル|宿|場所|店)|夕食(?:は|に)?何|ランチ(?:は|に)?何|どこで食べ|どこに泊|'
            r'もし雨|雨が降ったら|閉まってたら|行けるかな|行った方がいい|どっちがいい|何時に行く|何時に出発|何日間|'
            r'予約(?:でき|し(?:て|たい|ます|よう|ませんか)?|取れ|とり|お願|頼|する)|'
            r'(?:レストラン|ホテル|宿|席|テーブル|チケット)を.{0,10}(?:予約|確保|取)|'
            r'方が(?:早|速|安|良|い|楽|便利|近|遠|おすすめ)|どちらが|どっちが|それとも|より(?:早|安|良|便利)|'
            r'(?:で|に)?行(?:けます|けま|こう|きましょ|きたい|って)|(?:乗|使)って行|乗れます|乗ろう|乗るべき|'
            r'タクシー(?:を)?(?:呼|捕|拾|乗|使)(?:え|い|お|っ)'
        ),
        'question': re.compile(r'(?:ですか|ますか|でしょうか|いくら|何時|いつ|どこ|どうやって|どう行|どのくらい|必要|ありますか|できますか|使えますか|開いて|営業|閉館|閉まり|かかりますか)[？?。!！\s]*$|[？?]\s*$'),
        'topic': re.compile(
            r'何時|営業時間?|開(?:館|園|店|いて)|閉(?:館|園|店|まり)|休館|定休日|料金|チケット|入場料|いくら|無料|'
            r'予約|並(?:ぶ|び)|混雑|天気|気温|寒|暑|雨|雪|服装|安全|治安|支払い?|現金|カード|クレジット|アリペイ|alipay|wechat|微信|'
            r'パスポート|ビザ|身分証|wifi|wi-fi|sim|通信|ネット|トイレ|荷物|ロッカー|両替|為替|チップ|コンセント|充電|'
            r'写真|撮影|英語|メニュー|音声ガイド|車椅子|車いす|バリアフリー|地下鉄|バス|タクシー|電車|新幹線|空港|所要時間|乗り換え|直通|終電|始発|辛い'
        ),
    },
    'ru': {
        'greeting': re.compile(r'^\s*(?:привет|здравствуйте|извините|подскажите|скажите)[,،:：\s]*', re.I),
        'conj_split': re.compile(r'(?<![а-я])(?:и|но|а)\s+(?=(?:можно|могу|можем|мы|я|давай|заброн|замен|поед|пойд|возьм|взять|посет|откро|сколько|во\s+сколько|где|нужн)(?![а-я]))', re.I),
        'request': re.compile(
            r'(?<![а-я])(?:маршрут\w*|план\w*|расписани\w*|день\s*(?:\d+|один|два|три|четыре|пять|шесть|семь)|'
            r'\d+\s*[-–]?\s*[йм]?\s*(?:день|дн[яюем])|(?:перв|втор|трет|четверт|пят|шест|седьм|последн)\w*\s+(?:день|дн[яюем])|'
            r'измен\w*|помен\w*|замен\w*|перенес\w*|добав\w*|убер\w*|удал\w*|пропуст\w*|отмен\w*|сохран\w*|продолж\w*|'
            r'вместо|помедленн\w*|меньше\s+ходить|поменьше|побольше|продл\w*|сократ\w*|попозже|пораньше|'
            r'хочу|хотим|предпочита\w*|давай(?:те)?|посоветуй\w*|порекомендуй\w*|куда\s+пойти|где\s+поесть|где\s+остановиться|'
            r'что\s+поесть|какой\s+отель|если\s+(?:пойдет\s+дождь|закрыт\w*)|на\s+ужин|на\s+обед|сколько\s+дней|'
            r'забронир\w*|бронироват\w*|сделать\s+бронь|заказать\s+(?:столик|номер|отель|такси)|'
            r'можно\s+(?:ли\s+)?(?:забронир|заказ|поехать|пойти|съездить|заехать|посетить|взять\s+такси|сесть\s+на|доехать\s+на)|'
            r'мог(?:у|ем)\s+(?:ли\s+)?(?:поехать|пойти|взять\s+такси|забронир)|'
            r'поехать\s+(?:в|на|до)|взять\s+такси|пойти\s+в\s+|посетить\s+|'
            r'лучше|быстрее|дешевле|удобнее|предпочтительн\w*|или\s+(?:лучше|на\s+|в\s+|поехать|пойти|взять))(?![а-я])', re.I
        ),
        'question': re.compile(r'(?:\?$|(?<![а-я])(?:сколько|во\s+сколько|когда|где|как|нужн[аоы]?|можно|есть\s+ли|принимают\s+ли|работает\s+ли|открыт\w*|закрыт\w*|безопасн\w*|ли)(?![а-я]))', re.I),
        'topic': re.compile(
            r'(?<![а-я])(?:открыт\w*|открыва\w*|закрыт\w*|закрыва\w*|час\w*\s+работ\w*|время\s+работ\w*|работает|билет\w*|цен\w*|стоит|стоимост\w*|бесплатн\w*|'
            r'брон\w*|очеред\w*|погод\w*|холодн\w*|жарк\w*|дожд\w*|снег\w*|надеть|безопасн\w*|'
            r'оплат\w*|платить|наличн\w*|карт\w*|alipay|wechat|алипей|паспорт\w*|виз\w*|'
            r'wifi|wi-fi|вайфай|сим|интернет|туалет\w*|багаж\w*|камер\w*\s+хранени\w*|обмен|валют\w*|чаев\w*|розетк\w*|зарядк\w*|'
            r'фото|снимать|английск\w*|меню|аудиогид\w*|инвалидн\w+\s+коляск\w*|метро|автобус\w*|такси|поезд\w*|аэропорт\w*|пересадк\w*|прямой|остр\w*)(?![а-я])', re.I
        ),
    },
    'ko': {
        'greeting': re.compile(r'^\s*(?:안녕하세요|안녕|저기요|실례지만|궁금한\s*게\s*있어요)[,，:：\s]*'),
        'conj_split': re.compile(r'(?:\s+(?:그리고|또는|아니면|그런데)\s+)'),
        'request': re.compile(
            r'일정|여행\s*계획|스케줄|[0-9]+\s*일\s*차|[일이삼사오육칠팔구십]+\s*일\s*차|첫(?:째)?\s*날|둘째\s*날|셋째\s*날|넷째\s*날|다섯째\s*날|마지막\s*날|'
            r'바꿔|바꾸|변경|옮겨|추가|넣어|빼줘|삭제|제외|건너뛰|취소|저장|계속|'
            r'대신|천천히|덜\s*걷|줄여|늘려|늦게\s*출발|일찍\s*출발|'
            r'추천|어디서\s*먹|뭐\s*먹|어느\s*호텔|어느\s*식당|비가\s*오면|닫으면|몇\s*일|가는\s*게\s*좋|'
            r'예약(?:할|해|하|하죠|합시다|하겠|되나|될까|가능|좀|을\s*해|을\s*할)|예매(?:할|해|하|하죠|합시다)|'
            r'(?:더\s*)?(?:빠를까|빠른가|좋을까|좋은가|나을까|나은가|편할까|편한가|쌀까|싼가)|'
            r'(?:타는|가는|먹는|하는)\s*게\s*(?:빠|좋|나|편|싸|괜찮)|어느\s*쪽이|어떤\s*게\s*(?:더\s*)?(?:좋|빠|나|편)|'
            r'갈까요|가볼까요|가도\s*될까|가면\s*될까|갈\s*수\s*있|탈까요|탈\s*수\s*있|타고\s*갈|먹을까요|들를까요|볼까요|할까요|할까\s*해요'
        ),
        'question': re.compile(r'(?:인가요|나요|가요|까요|해요|돼요|되나요|있나요|있어요|필요한가요|필요해요|얼마|몇\s*시|언제|어디|어떻게|왜|가능한가요|받나요|열어요|닫아요)[?？。!\s]*$|[?？]\s*$'),
        'topic': re.compile(
            r'몇\s*시|운영\s*시간|영업\s*시간|열(?:어|리|나요)|닫(?:아|히|나요)|휴무|휴관|티켓|입장료|가격|얼마|요금|무료|'
            r'예약|예매|줄|대기|혼잡|날씨|기온|춥|더|비|눈|옷차림|안전|치안|'
            r'결제|지불|현금|카드|신용카드|알리페이|위챗|alipay|wechat|여권|비자|신분증|'
            r'와이파이|wifi|유심|sim|인터넷|화장실|짐|보관|락커|환전|환율|팁|콘센트|충전|'
            r'사진|촬영|영어|메뉴|오디오\s*가이드|휠체어|지하철|버스|택시|기차|고속철|공항|환승|직통|막차|첫차|매운|맵'
        ),
    },
    'fr': {
        'cue': re.compile(r"(?<![a-z])(?:est-ce|combien|faut-il|peut-on|puis-je|a\s+quelle\s+heure|ou\s+(?:est|sont|puis)|y\s+a-t-il|accepte[nt]?|ouvert\w*|ouvr\w*|ferm\w*|billets?|horaires?|reservation|especes|carte\s+bancaire|aeroport|cite\s+interdite|musee)(?![a-z])", re.I),
        'greeting': re.compile(r'^\s*(?:bonjour|bonsoir|salut|excusez-moi|pardon)[,\s:]*', re.I),
        'conj_split': re.compile(r"(?<![a-z])(?:et|mais|puis)\s+(?=(?:on|nous|je|tu|il|elle|vous|ils|elles|peut-on|puis-je|est-ce|faut-il|dois-je|combien|a\s+quelle|ou|y\s+a-t-il)(?![a-z]))", re.I),
        'request': re.compile(
            r"(?<![a-z])(?:itineraire|programme|plan|planning|"
            r"jour\s*(?:\d+|un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix)|"
            r"(?:\d+\s*(?:er|e|eme)|premier|premiere|deuxieme|troisieme|quatrieme|cinquieme|sixieme|septieme|dernier|derniere)\s+jour|"
            r"changer|change|remplacer|remplace|deplacer|deplace|ajouter|ajoute|enlever|enleve|retirer|supprimer|sauter|annuler|enregistrer|sauvegarder|continuer|"
            r"au\s+lieu|plutot\s+qu|mieux\s+de|meilleur\w*|plus\s+lent|moins\s+de\s+marche|raccourcir|prolonger|partir\s+plus\s+tard|partir\s+plus\s+tot|"
            r"plus\s+(?:rapide|pratique|simple|cher|economique)\s+(?:de|que|d')|"
            r"on\s+(?:va|y\s+va|peut|pourrait|devrait)|nous\s+(?:voulons|voudrions|preferons)|je\s+(?:veux|voudrais|prefere)|"
            r"reserver|faire\s+(?:une|la)\s+reservation|prendre\s+(?:une|la)\s+reservation|"
            r"aller\s+(?:au|a\s+la|a\s+l'|aux)\s+(?:parc|musee|zoo|restaurant|hotel|plage|centre|quartier|temple)|"
            r"prendre\s+(?:le|la|un|une)\s+(?:bus|metro|taxi|train|tram)|visiter\b|notre\s+visite|ma\s+visite|"
            r"recommand\w*|conseill\w*|ou\s+(?:manger|diner|dejeuner|dormir)|quel\s+hotel|quel\s+restaurant|s[' ]il\s+pleut|si\s+c[' ]est\s+ferme|combien\s+de\s+jours)(?![a-z])", re.I
        ),
        'question': re.compile(r"(?:\?$|(?<![a-z])(?:est-ce\s+que|combien|faut-il|dois-je|peut-on|puis-je|a\s+quelle\s+heure|ou\s+est|ou\s+sont|y\s+a-t-il|accepte-t-on|est-il|est-elle|sont-ils)(?![a-z]))", re.I),
        'topic': re.compile(
            r"(?<![a-z])(?:ouvert\w*|ouvr\w*|ferm\w*|horaires?|heures?\s+d[' ]ouverture|billet\w*|tarif\w*|prix|cout\w*|combien|gratuit\w*|"
            r"reserv\w*|file\s+d[' ]attente|meteo|temps|froid|chaud|pluie|neige|porter|vetements?|securite|sur\w*|"
            r"pay\w*|especes|carte\w*|alipay|wechat|passeport|visa|identite|"
            r"wifi|sim|internet|toilettes?|bagages?|consigne|change|devise|pourboire|prise|chargeur|"
            r"photo\w*|anglais|menu|audio[- ]?guide|fauteuil\s+roulant|pmr|metro|bus|taxi|train|aeroport|correspondance|direct|epice)(?![a-z])", re.I
        ),
    },
    'es': {
        'cue': re.compile(r"(?:[¿]|(?<![a-z])(?:cuanto|cuando|donde|necesito|puedo|hay\s+que|a\s+que\s+hora|aceptan|abiert\w*|cerrad\w*|entrada\w*|horario\w*|reserva|efectivo|tarjeta|aeropuerto|museo)(?![a-z]))", re.I),
        'greeting': re.compile(r'^\s*(?:hola|buenos\s+dias|buenas\s+tardes|disculpe|perdona)[,\s:]*', re.I),
        'conj_split': re.compile(r"(?<![a-z])(?:y|pero|luego)\s+(?=(?:puedo|podemos|vamos|voy|hay|reserv|visit|tom|cambi|ir|abre|cierra|cuanto|aceptan|hacemos|hago)(?![a-z]))", re.I),
        'request': re.compile(
            r"(?<![a-z])(?:itinerario|plan|agenda|"
            r"dia\s*(?:\d+|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)|"
            r"(?:\d+\s*[ºªoa°]?|primer|primero|primera|segundo|segunda|tercer|tercero|tercera|cuarto|cuarta|quinto|quinta|sexto|sexta|septimo|septima|ultimo|ultima)\s+dia|"
            r"cambi\w*|reemplaz\w*|mov(?:er|amos)|mueve|anad\w*|agreg\w*|quit\w*|elimin\w*|salt\w*|cancel\w*|guard\w*|continu\w*|"
            r"en\s+lugar\s+de|en\s+vez\s+de|mas\s+lento|menos\s+caminar|acortar|alargar|salir\s+mas\s+tarde|salir\s+mas\s+temprano|"
            r"mejor\s+(?:ir|tomar|coger|viajar|en)|mas\s+(?:rapido|barato|conveniente|practico)\s+(?:ir|tomar|en|que)|o\s+mejor|"
            r"reservar|hacer\s+(?:una|la)\s+reserva|sacar\s+(?:una|la)\s+reserva|pedir\s+(?:una|la)\s+reserva|reserva\s+del?\s+hotel|para\s+(?:cenar|almorzar|desayunar)|"
            r"(?:puedo|podemos|se\s+puede|debo|deberia)\s+(?:ir|visitar|tomar|coger|agarrar|hacer\s+la\s+reserva|reservar|cenar|almorzar|comer|quedarme|quedarnos)|"
            r"ir\s+al?\s+(?:museo|parque|zoo|zoologico|restaurante|hotel|centro|templo)|tomar\s+el\s+(?:autobus|bus|metro|taxi|tren)|visitar\s+el\s+|si\s+(?:voy|vamos|tomo|tomamos|llegamos)|"
            r"podemos|deberiamos|quiero|queremos|prefiero|preferimos|vamos\s+a|recomiend\w*|sugier\w*|"
            r"donde\s+(?:comer|cenar|almorzar|dormir)|que\s+hotel|que\s+restaurante|si\s+llueve|si\s+esta\s+cerrado|cuantos\s+dias)(?![a-z])", re.I
        ),
        'question': re.compile(r"(?:\?$|(?<![a-z])(?:cuanto|cuando|donde|como|necesito|puedo|se\s+puede|hay\s+que|a\s+que\s+hora|aceptan|esta\s+abiert\w*|abre|cierra)(?![a-z]))", re.I),
        'topic': re.compile(
            r"(?<![a-z])(?:abiert\w*|cerrad\w*|abre|cierra|horario\w*|entrada\w*|boleto\w*|precio\w*|cuesta|cuanto|gratis|gratuit\w*|"
            r"reserv\w*|fila|cola|clima|tiempo|frio|calor|lluvia|nieve|ropa|segur\w*|"
            r"pagar|pago|efectivo|tarjeta\w*|alipay|wechat|pasaporte|visa|identificacion|"
            r"wifi|sim|internet|bano\w*|equipaje|consigna|cambio|moneda|propina|enchufe|cargador|"
            r"foto\w*|ingles|menu|audioguia|silla\s+de\s+ruedas|metro|autobus|bus|taxi|tren|aeropuerto|transbordo|directo|picante)(?![a-z])", re.I
        ),
    },
}


def _fold_latin_consult(text):
    out = []
    for ch in text:
        code = ord(ch)
        if code < 0x0250 or 0x1e00 <= code <= 0x1eff:
            for part in unicodedata.normalize('NFD', ch):
                if unicodedata.category(part) != 'Mn':
                    out.append(part)
        else:
            out.append(ch)
    return ''.join(out).replace('œ', 'oe').replace('æ', 'ae')


def _i18n_plain_fact_question(straight):
    """Strict 5-locale pure-fact whitelist, active only for locales enabled in cj_api.i18n_locales."""
    allowed_extra = set(enabled_locales()) - {'zh', 'en'}
    if not allowed_extra:
        return False
    if _PLAN_WORDS.search(straight) or _REQUEST.search(straight):
        return False
    if _I18N_KANA.search(straight):
        lang, norm = 'ja', unicodedata.normalize('NFKC', straight)
    elif _I18N_CYRILLIC.search(straight):
        lang, norm = 'ru', unicodedata.normalize('NFKC', straight).casefold().replace('ё', 'е')
    elif _I18N_HANGUL.search(straight):
        lang, norm = 'ko', unicodedata.normalize('NFKC', straight)
    else:
        folded = _fold_latin_consult(unicodedata.normalize('NFKC', straight).casefold())
        fr_hit = 'fr' in allowed_extra and _I18N_CONSULT_RULES['fr']['cue'].search(folded) is not None
        es_hit = 'es' in allowed_extra and _I18N_CONSULT_RULES['es']['cue'].search(folded) is not None
        if fr_hit and not es_hit:
            lang, norm = 'fr', folded
        elif es_hit and not fr_hit:
            lang, norm = 'es', folded
        else:
            return False
    if lang not in allowed_extra:
        return False
    rule = _I18N_CONSULT_RULES[lang]
    if rule['request'].search(norm):
        return False
    question = rule['greeting'].sub('', norm).strip()
    conj_split = rule.get('conj_split')
    clauses = []
    for part in _I18N_CLAUSE_SPLIT.split(question):
        subparts = conj_split.split(part) if conj_split is not None else (part,)
        for sub in subparts:
            sub = sub.strip()
            if sub:
                clauses.append(sub)
    if not clauses:
        return False
    # Require an explicit interrogative marker (never a bare English question with a stray loanword).
    if lang in ('fr', 'es') and not any(rule['question'].search(part) for part in clauses):
        return False
    has_question = ('?' in straight or '？' in straight) or any(rule['question'].search(part) for part in clauses)
    if not has_question:
        return False
    for part in clauses:
        if len(clauses) > 1 and not rule['question'].search(part):
            return False
        if not rule['topic'].search(part):
            return False
    return True


_NON_ZH_EN_CONSULT_RE = re.compile(
    r'[¿\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff\u0400-\u04ff\u0500-\u052f\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]|'
    r"(?<![a-z])(?:est-ce|combien|faut-il|peut-on|puis-je|a\s+quelle\s+heure|ou\s+(?:est|sont|puis)|y\s+a-t-il|reserver|plutot\s+qu|notre\s+visite|musee|billet\w*|horaire\w*|aeroport|"
    r"puedo|podemos|hay\s+que|reservar|reserva|cuanto|a\s+que\s+hora|aceptan|museo|entrada\w*|boleto\w*|abiert\w*|cerrad\w*|zoologico|autobus|dia\s+dos|jour\s+deux)(?![a-z])",
    re.I,
)


def plain_fact_question(text):
    """True when the words are clearly a question about a fact and not a request about the plan (#2807)."""
    straight = text.replace('\u2019', "'").replace('\u2018', "'")
    folded = _fold_latin_consult(unicodedata.normalize('NFKC', straight).casefold())
    if _NON_ZH_EN_CONSULT_RE.search(folded):
        return _i18n_plain_fact_question(straight)
    if _plain_fact_question_zh_en(straight, text):
        return True
    return _i18n_plain_fact_question(straight)


def _plain_fact_question_zh_en(straight, text):
    if _WHOLE_FACT.fullmatch(straight.strip()):
        return True
    if not (_FACT_QUESTION.search(straight) or _QUESTION_END.search(straight)):
        return False
    # A fact question cannot qualify a neighbouring edit, even if intake missed its source.
    question = _GREETING.sub('', straight).strip()
    prefix = re.match(r'([^，,：:]+)[，,：:]', question)
    named_topic = prefix is not None and prefix[1].strip().casefold() in _LANDMARKS
    if named_topic:
        question = question[prefix.end():]
    clauses = [part.strip() for part in _CLAUSE_END.split(question) if part.strip()]
    if any(_changes_visit(part) for part in clauses):
        return False
    # Only a whole turn of complete service/price questions qualifies for the
    # exception. A recognised connection cannot vouch for a neighbouring clause.
    if clauses and all(_service_question(part) or _COST_QUERY.fullmatch(part) for part in clauses):
        return True
    if _REQUEST.search(straight) or _PLAN_WORDS.search(text):
        return False
    if len(clauses) == 2 and _PAYMENT_QUESTION.fullmatch(clauses[0]) and _PAYMENT_CHOICE.fullmatch(clauses[1]):
        return True
    # Only a complete question may follow a detached landmark. Otherwise the
    # generic ending in "故宫，能先吃饭吗？" would turn a request into a fact.
    for part in clauses:
        if (named_topic or len(clauses) > 1) and not _FACT_QUESTION.search(part):
            if named_topic or not _QUESTION_END.search(part):
                return False
        transit = _TRANSIT.search(part)
        if transit and _MODE_EDIT.search(part):
            return False
        if _FACT_TOPIC.search(part):
            continue
        if not transit:
            return False
        if not _TRANSIT_DETAIL.search(part) and not (len(clauses) == 1 and _direct_connection(part)):
            return False
    return bool(clauses)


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
    """True when this planning-conversation turn is a question to answer, not a step of the plan.

    #2807 L2 (reminders 568): the intake may also call a plain fact question "plan" ("熊猫基地几点开门？" came back as
    a three-day itinerary). That label alone does not keep it in the plan flow: the turn must still give the plan
    nothing (no field sourced from it), not be the planning request itself, and pass the plain-fact fence."""
    if not planning or intake.intent not in ('consult', 'plan') or booking_unclear or held:
        return False
    if intake.planning_request_index == current or intake.publication_hold:
        return False
    if _current_sources(intake, current):
        return False
    if not plain_fact_question(text):
        return False
    return planning_consult_enabled()
