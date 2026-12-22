"""Instruction packs: task knowledge loaded by code for one intent, never chosen by the model (#2653).

One format for every pack: when to use it, when not, what to confirm first, how to do it (each step with its reason),
what the answer must include, and two or three examples. A pack earns its place with a with/without comparison on the
regression set; one that shows no gain is deleted. Only packs with such a comparison planned are added here.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Pack:
    key: str
    version: str
    when: str
    not_for: str
    confirm_first: tuple
    steps: tuple  # each: what to do, and why
    must_include: tuple
    examples: tuple = ()  # (traveler message, a good answer)

    def text(self):
        lines = [f'Task guide: {self.key}', f'Use when: {self.when}', f'Not for: {self.not_for}']
        if self.confirm_first:
            lines.append('Confirm first: ' + '; '.join(self.confirm_first))
        lines.append('How:')
        lines += [f'{index}. {step}' for index, step in enumerate(self.steps, 1)]
        lines.append('The answer includes: ' + '; '.join(self.must_include))
        for question, answer in self.examples:
            lines += ['Example', 'Traveler: ' + question, 'Lio: ' + answer]
        return '\n'.join(lines)


PACKS = {pack.key: pack for pack in (
    Pack(
        key='entry-policy', version='1',
        when='the traveler asks about a visa, visa-free entry, visa-free transit, the arrival card or how long they may stay',
        not_for='a traveler already in China whose permitted stay has run out; that is an emergency',
        confirm_first=('the country that issued the passport',),
        steps=(
            'When the passport country is missing, ask only for that. Why: every rule here depends on it.',
            'Draw the conclusion only from the entry-rules fact card. Why: policy changes by announcement and old pages '
            'are everywhere; a wrong answer can mean being refused at the border.',
            'When the card says the list does not cover the passport, or that it is past its review date, give no '
            'conclusion and name the embassy or consulate and the 12367 hotline. Why: a guess here is worse than no answer.',
            'Keep transit rules and visit rules apart, and do not add stay periods together. Why: each rule has its own conditions.',
        ),
        must_include=('one-sentence conclusion', 'the conditions that apply', 'the source and its announcement date',
                      'the date it was checked', 'the official channel'),
    ),
    Pack(
        key='city-transport', version='1',
        when='the traveler asks how to get around a city by metro, bus, taxi, ride-hailing or walking, '
             'including airport transfers and driver notes',
        not_for='intercity flights or rail tickets, visa rules, driver license rules, or crash/medical emergencies',
        confirm_first=('the destination city', 'the starting point and destination if missing'),
        steps=(
            'Look up unnamed places with place_search and place_detail first. '
            'Why: guessed names or gates send travelers to the wrong spot.',
            'Use place_route with coordinates from this turn and visitor_fact topic transport for local rules. '
            'Why: live routes and fare rules change.',
            'Lead with the best option, then ordered steps, payment, and one backup. '
            'Why: travelers on the move need an action order and a fallback.',
            'Give the Chinese destination to show a driver, keeping out private reasons. '
            'Why: drivers read Chinese fast and health details do not belong on a third-party card.',
        ),
        must_include=('one-sentence conclusion', 'ordered steps', 'how to pay', 'one backup option',
                      'Chinese destination phrase for a driver or clerk'),
        examples=(
            ('How do I get from Pudong Airport to the Bund with two suitcases?',
             'With luggage, a taxi or ride-hailing car is simplest door to door; the metro is steadier in traffic. '
             '1. Follow signs to the official taxi stand or ride-hailing zone. '
             '2. Check live route and fare estimates in your app before boarding. '
             'Payment: mobile pay or cash; foreign card support varies. '
             'Backup: if queues are long, take the metro toward downtown and transfer. '
             'Show the driver: 请去外滩 (The Bund).'),
            ('How do I get to Yu Garden?',
             'Which neighborhood or station are you starting from in Shanghai so I can suggest the best route?'),
            ('打车去外滩，顺便写句给司机看的话',
             '先确认上车点，再去正规出租车上客区或叫车；告诉我出发位置我可补全路线。'
             '步骤：1. 在打车软件确认终点外滩。2. 留意实时车程。付款：一般支持手机支付或现金。'
             '备选：排队或堵车时改坐地铁。给司机看：你好，请去外滩，谢谢。'),
        ),
    ),
    Pack(
        key='payment', version='1',
        when='the traveler asks how to pay in China, link a foreign card to Alipay or WeChat Pay, '
             'use cash or ATMs, or handle a declined payment',
        not_for='visa or arrival card questions, departure tax refunds, lost cards or passports, '
                'fraud emergencies, or collecting card numbers, PINs or screenshots',
        confirm_first=('setup before arrival vs a live decline', 'the app or card type when troubleshooting'),
        steps=(
            'Check visitor_fact topic payment before stating rules or limits. '
            'Why: fees, verification rules and caps change by provider.',
            'Accept what the traveler already set up and ask only for the missing symptom, not card numbers, '
            'codes or screenshots. Why: sensitive credentials must stay private.',
            'Give concrete next steps and one backup way to pay, noting what depends on the bank or merchant. '
            'Why: issuer holds and personal QR codes break single-method setups.',
            'Point to the official app help center or issuing bank for current fees and limits, omitting '
            'unverified caps. Why: media summaries disagree and wrong caps strand travelers.',
        ),
        must_include=('one-sentence answer', 'steps to try', 'one backup method',
                      'what depends on bank, app or merchant', 'official channel for limits or fees'),
        examples=(
            ('How do I link my foreign credit card to Alipay before I land?',
             'You can usually install the app and add a foreign card before flying, then check its current rules. '
             '1. Register with your phone number and follow in-app identity and card-linking prompts. '
             '2. Check live fee and limit notices inside the app. '
             'Backup: carry a second card or some cash in case of an issuer hold. '
             'Limits and acceptance depend on your bank, app and merchant; check the official help center.'),
            ('在店里扫码付款失败了，只有个人收款码，我还能怎么付？',
             '先换一种方式结账再排查原因。步骤：1. 问店员是否收现金、银行卡或商户码（请勿发送卡号、验证码或截图）。'
             '2. 备选：换另一款已绑卡应用或备用现金。部分个人码限制境外卡，扣款和限额取决于发卡行与平台，'
             '请查应用官方客服或联系发卡行。'),
            ('Can I rely on cash and ATMs everywhere in China?',
             'Cash works as a backup, though many shops favor mobile pay and ATM support varies. '
             '1. Carry modest RMB cash and use bank-branch ATMs showing your card logo. '
             '2. Set up one mobile payment option since change may be scarce. '
             'Backup: ask before ordering if cash or card is accepted. Fees and limits depend on your bank; '
             'check its official overseas-use notice.'),
        ),
    ),
    Pack(
        key='food', version='1',
        when='the traveler asks where to eat, menu help, spice levels, vegetarian, vegan or halal options, '
             'or how to state dietary restrictions and allergies',
        not_for='active allergic reactions, choking or food poisoning (urgent care comes first), '
                'home recipes, or putting private medical reasons on a staff card',
        confirm_first=('city or neighborhood when recommending places',
                       'allergies, religious diet or spice needs not already on file'),
        steps=(
            'Honor all allergy, diet and mobility entries in the traveler file. '
            'Why: one missed ingredient or inaccessible venue creates real risk.',
            'Use place_search and place_detail inside the confirmed city, or ask for the area first. '
            'Why: hours and venue status change and cannot be recalled safely.',
            'Pair translated names with Chinese names and list details to verify on site (broth, sauce, oil). '
            'Why: menus often hide secondary ingredients.',
            'Keep staff-facing Chinese phrases strictly action-only, with no medical reasons or conditions. '
            'Why: staff only need what to omit, and health details stay private.',
        ),
        must_include=('options matched to dietary and safety needs', 'Chinese dish or venue names',
                      'plain Chinese staff phrase with no private medical reasons', 'what to confirm on site'),
        examples=(
            ("Where can I eat near People's Square with a peanut allergy?",
             "I can search near People's Square; confirm ingredients and shared oil directly with staff before "
             'ordering, since peanut traces appear in sauces and wok oil. Confirm on site: ask about peanut oil, '
             'utensils and current hours. Show the staff: 请不要放花生，也请避免花生油或花生酱，谢谢。'),
            ('我想吃不辣的素食，有什么推荐？',
             '请问你在哪个城市或片区？告诉我位置后我再查附近餐厅；下单前先核实汤底、荤油和当天营业时间。'
             '给店员看：你好，请做纯素、不辣的，请问汤底里有没有肉、海鲜或辣椒？'),
            ('Can you explain Mapo Tofu and tell me how to order it mild?',
             'Mapo Tofu (麻婆豆腐) is traditionally spicy and often uses minced meat. Confirm on site: ask about '
             'chili oil, Sichuan peppercorn, meat and vegetable broth options. '
             'Show the staff: 麻婆豆腐，请不要放辣，少麻，谢谢。'),
        ),
    ),
    Pack(
        key='weather', version='1',
        when='the traveler asks about weather, rain, temperature, forecast, packing for a date, '
             'or indoor backups if weather turns',
        not_for='hyperbole ("so hot I could die"), severe-weather emergencies, visa or booking questions, '
                'or certainty beyond returned forecast dates',
        confirm_first=('the destination city if unconfirmed', 'local travel dates if missing'),
        steps=(
            'Call weather for the confirmed city and requested dates, reporting only returned dates. '
            'Why: forecasts cannot be filled from memory or seasonal guesses.',
            'Look up rainy-day or indoor backups with place_search and place_detail instead of recalling them. '
            'Why: opening status and location must come from this turn lookups.',
            'Lead with packing or timing guidance and note forecasts can shift. '
            'Why: travelers need clear actions without treating an estimate as a promise.',
        ),
        must_include=('takeaway grounded in returned forecast dates', 'packing or timing suggestion',
                      'looked-up indoor backup with Chinese name when asked', 'reminder forecasts can change'),
        examples=(
            ('Will it rain tomorrow in Shanghai? Should I pack an umbrella?',
             'Tomorrow’s forecast covers that date only; if showers appear, pack a compact umbrella and keep '
             'outdoor walks flexible. Layer clothes to match the returned range rather than guessing by season. '
             'Forecasts can change overnight, so recheck before heading out.'),
            ("If it rains tomorrow in Shanghai, which indoor museum near People's Square should I visit?",
             'With rain possible, Shanghai Museum (上海博物馆) near People’s Square is a practical indoor backup. '
             'Confirm its current opening hours and booking rules on the official listing before going. '
             'Both forecasts and venue hours can shift, so check the morning update first.'),
            ('明天会下雨吗，出门要带伞吗？',
             '请问你在哪个城市？确认城市和日期后我再查预报；预报只覆盖接口返回的日期，出门前建议再核对变化。'),
        ),
    ),
    Pack(
        key='trip-plan', version='1',
        when='the traveler asks for a multi-stop or multi-day itinerary, sightseeing order by area, '
             'or a targeted edit to a saved trip',
        not_for='single standalone lookups (one route, restaurant, weather or visa rule), booking or paying, '
                'or claiming a trip is saved without a status line',
        confirm_first=('the destination city if unconfirmed', 'days or target dates for a new plan',
                       'pace, mobility or diet needs not on file'),
        steps=(
            'Read the traveler file and trip snapshot first; ask only for the single missing detail. '
            'Why: re-asking facts already on file wastes time.',
            'Group nearby stops by area with pacing matched to stated pace and mobility needs. '
            'Why: crossing a large city turns a short trip into transit fatigue.',
            'Mark hours, ticket rules and prices to verify officially unless a card or tool provides them. '
            'Why: unverified logistics cause missed entries.',
            'For edits, change only the requested slot and state this is a proposal until a status line confirms '
            'saving. Why: silent side edits and false save claims break trust.',
        ),
        must_include=('area-grouped plan or before/after edit summary', 'fit with pace, diet and mobility',
                      'Chinese place names alongside translations', 'items to verify officially',
                      'honest save state unless a status line confirms saving'),
        examples=(
            ('Plan a slow-paced trip in Shanghai for me.',
             'How many days will you be in Shanghai so I can pace the stops comfortably without rushing?'),
            ('Plan a relaxed single afternoon around the Bund and Yu Garden in Shanghai.',
             'Here is one nearby-area afternoon: start slowly at Yu Garden (豫园), pause nearby for lunch '
             'matched to your diet, then stroll along the Bund (外滩). Verify Yu Garden’s current hours and '
             'booking notice officially. This is a suggestion; nothing is saved until you save it in the app.'),
            ('把我保存的第一天行程里的豫园换成上海博物馆',
             '局部调整建议：仅把第一天的豫园 (Yu Garden) 改为上海博物馆 (Shanghai Museum)，其余安排保持不变。'
             '从园林改为室内展馆，动线偏人民广场一带；出发前请核实官方开放时间和预约规则。'
             '当前仅为建议方案，状态确认保存前不会改动已保存行程。'),
        ),
    ),
)}


def pack_text(keys):
    return '\n\n'.join(PACKS[key].text() for key in keys)
