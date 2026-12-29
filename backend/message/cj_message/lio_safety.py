"""Safety must-include lines for Lio answers (W2-6, #1733).

For four kinds of question (emergency first aid, lost documents, seeing a doctor,
dietary restrictions) an answer must contain a few essentials. With
CJ_LIO_SAFETY_LINES=1, after the model's answer has streamed, code checks the
visible text and appends one fixed line for every essential that is missing.
An answer that already covers the essentials gets no extra line.

One kind of sentence is removed (P0-4, 12-08 drill): when the current message or
one of the traveler's recent messages in the same conversation names a food
allergy, a sentence advising them to taste or test a small amount is dropped while
the answer streams, and the first such sentence is replaced by one fixed line
(see without_tasting). A removed sentence with emergency or medical content ("有不良
反应立即拨打 120") is followed by the fixed 120 line, once per answer. Nothing else in
the model text is removed or rewritten.

The lines are fixed, reviewed text: emergency numbers 120 and 110, reporting a
lost passport to the police and contacting the traveler's embassy or consulate,
where to see a doctor, and telling staff about a dietary restriction. They give
no diagnosis, no medicine and no personal eligibility.
"""
from bisect import bisect_right
from dataclasses import dataclass
import os
import re
import unicodedata

I18N_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')


def _fold_i18n(text):
    """Strip Cf format chars, NFKC, casefold, ё->е, and fold Latin diacritics preserving й/dakuten/Hangul."""
    if text.isascii():
        return text.casefold()
    cleaned = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf')
    norm = unicodedata.normalize('NFKC', cleaned).casefold()
    out = []
    prev_latin = False
    for ch in norm:
        if unicodedata.category(ch) == 'Mn':
            if not prev_latin:
                out.append(ch)
            continue
        if ch == 'ё':
            out.append('е')
            prev_latin = False
            continue
        if ch == 'œ':
            out.append('oe')
            prev_latin = True
            continue
        if ch == 'æ':
            out.append('ae')
            prev_latin = True
            continue
        cp = ord(ch)
        if 0x00C0 <= cp <= 0x024F or 0x1E00 <= cp <= 0x1EFF:
            base = ''.join(c for c in unicodedata.normalize('NFD', ch) if unicodedata.category(c) != 'Mn')
            out.append(base)
            prev_latin = bool(base) and base[-1].isascii() and base[-1].isalpha()
        else:
            out.append(ch)
            prev_latin = ch.isascii() and ch.isalpha()
    return ''.join(out)


@dataclass(frozen=True)
class Requirement:
    key: str
    question: re.Pattern
    # Every pattern must appear in the answer (not negated); each missing one adds its own line.
    essentials: tuple  # ((pattern, {'zh': line, 'en': line}), ...)
    # A question that also matches this is about something else (e.g. allergy medicine, not food).
    unless: re.Pattern | None = None
    # (requirement, pattern): skip this one when that requirement applies to the question and the pattern does not match.
    yields_to: tuple | None = None


_I = re.I
_EMERGENCY_LINE = ((re.compile(r'(?<![0-9])120(?![0-9]|\s*(?:元|块|分钟|公里|米|yuan|RMB|CNY|minutes?|km|m\b))', _I),
                    {'zh': '紧急情况请立即拨打 120 叫救护车；需要警察请拨 110。',
                     'en': 'In an emergency call 120 for an ambulance now; for the police call 110.'}),)
# #2585: for a severe allergic reaction and after removed tasting advice, the same reviewed line without the police
# number (a food allergy is no police matter). Same 120 check, so an answer that already gives 120 gets nothing.
_AMBULANCE_LINE = ((_EMERGENCY_LINE[0][0],
                    {'zh': '紧急情况请立即拨打 120 叫救护车。',
                     'en': 'In an emergency call 120 for an ambulance now.'}),)
# Severe allergic reaction (Lab 12-08, three Opus reviews of #2525): an airway sign next to an allergy or a common
# allergen, a swollen face or lips next to a food or a sting (not cosmetics, pollen or the dentist), two signs together
# with at least one in the airway, or anaphylaxis. Allergies are often asked about in advance (a history, a what-if, how
# to tell the waiter, which dishes to avoid), which stays dietary; a question that says it is happening now ("现在",
# "肿了", "吃了花生喉咙肿", "ate", "now") is always checked, because a missed 120 costs more than an extra line.
# Lab 12-08 offline run (#2529): "喉咙有点紧", "throat feels tight", "wheezing", a tingling mouth next to a tight throat,
# a swollen face written before the food, and food and signs in different sentences of a message that says it is
# happening now. "宝贝" (a child, not a shellfish) and "鱼香" (a sauce, no fish) are no allergen; "一紧张嗓子就发紧" is nerves.
_AIRWAY_ZH = (r'(?<!紧张)(?:喉咙|嗓子)[^。？！?!，,]{0,3}(?:肿|发紧|紧(?!张))|喉头水肿|舌头[^。？！?!]{0,4}肿|呼吸[^。？！?!]{0,3}困难'
              r'|喘不上气|喘不过气|上不来气|透不过气')
_FACE_ZH = r'(?:嘴唇|嘴|脸)[^。？！?!]{0,4}肿'
_FOODS_ZH = r'花生|坚果|海鲜|虾|蟹|(?<!宝)贝|鸡蛋|牛奶|芒果|鱼(?!香)|蜂|蛰|蜇'
_AIRWAY_EN = (r"(?:throat|tongue)(?:'s| is| was| feels?| felt| is getting)? (?:swelling|swollen|swelled|closing|tight|tighter)"
              r"|can[’']?t breathe|cannot breathe|trouble breathing|struggling to breathe")
_FACE_EN = r"(?:lips?|face)(?:'s| is| are| was| were)? (?:swelling|swollen|swelled)"
_FOODS_EN = r'peanuts?|tree nuts?|shellfish|shrimps?|prawns?|crab|seafood|eggs?|milk|mango|bee|wasp|stung|sting'
# Wheezing only with a food, a swollen face, hives or "allergic reaction" (hay fever and asthma wheeze too); a tingling
# mouth or hives only next to an airway sign or wheezing (Sichuan pepper tingles too, hives alone are no emergency).
_WHEEZE_EN = r'\bwheez(?:e|es|ed|ing|y)\b'
_TINGLE_EN = r"(?:mouth|lips?|tongue)(?:'s| is| are| was| were| feels?)? tingl(?:e|es|ed|ing|y)\b|\bhives\b"
# For signs in different sentences: the food must have been eaten (or be the allergy), not just named
# ("拔完牙脸肿了，能吃鸡蛋吗", "I love shrimp").
_EATEN_ZH = (r'(?:吃了|吃完|刚吃|吃过|喝了|误食|吃到)[^。？！?!，,]{0,8}(?:' + _FOODS_ZH + r')|(?:' + _FOODS_ZH + r')过敏'
             r'|(?:蛰|蜇)了')
_NOT_ALLERGY = r'上火|高反|高原反应|拔牙|拔完牙|牙医|\b(?:dentist|altitude|wisdom tooth)\b'
_EATEN_EN = (r'\b(?:ate|eaten|eating|had)\b[^.?!]{0,30}\b(?:' + _FOODS_EN + r')\b'
             r'|\ballergic to (?:\w+ ){0,2}(?:' + _FOODS_EN + r')\b|\b(?:nut|peanut|shellfish|seafood|egg) allergy\b|\bstung\b')
_ALLERGY_NOW = (r'现在|刚才|刚刚|突然|正在|已经|会不会是过敏|是不是过敏|好像是过敏'
                r'|(?:肿|紧|困难|喘不上气|喘不过气|上不来气|透不过气)了|(?:蛰|蜇)了'
                r'|吃了[^。？！?!会]{0,12}(?:' + _AIRWAY_ZH + r'|' + _FACE_ZH + r')'
                r'|\b(?:right now|now|is having|ate|eaten|just (?:ate|had|got)|stung)\b')
_ALLERGY_ASKED_AHEAD = (r'过敏史|有过[^。？！?!]{0,6}过敏性休克|以前|曾经|会不会|会[^。，,？！?!]{0,4}(?:' + _AIRWAY_ZH + r'|'
                        + _FACE_ZH + r')|万一|带什么药|要带什么|预防|怎么说|怎么跟[^。？！?!]{0,8}说|沟通|服务员|哪些菜|什么菜|避开|'
                        r'\b(?:history of|in case|how (?:do I|to) (?:say|tell|explain)|explain|waiters?|which dishes|avoid'
                        r'|common with|is it common|safe to eat|are safe)\b')
# Lab 12-08: "an unresponsive Klook reservation" is about a booking. Each "unresponsive" counts unless it directly
# describes a booking, an app or the like, or a channel ("unresponsive on WeChat"); a place after it ("unresponsive in
# hotel") or a thing elsewhere in the message never takes a person out.
_UNRESPONSIVE_EN = (r'\bunresponsive\b(?!\s+(?:[\w’\x27-]+\s+)?(?:reservations?|bookings?|orders?|apps?|websites?|pages?'
                    r'|accounts?|listings?|sellers?|vendors?|e-?mails?|messages?|chats?)\b'
                    r'|\s+(?:on|via|over|by) (?:wechat|whatsapp|e-?mail|messages?|chat|text|klook|airbnb)\b)')
_SEVERE_ALLERGY = Requirement('emergency', re.compile(
        r'过敏性休克|\banaphyla\w*'
        r'|(?:过敏|' + _FOODS_ZH + r')[^。？！?!]{0,12}(?:' + _AIRWAY_ZH + r')'
        r'|(?:' + _AIRWAY_ZH + r')[^。？！?!]{0,12}(?:过敏|' + _FOODS_ZH + r')'
        r'|(?:' + _FOODS_ZH + r')[^。？！?!]{0,12}(?:' + _FACE_ZH + r')|(?:' + _FACE_ZH + r')[^。？！?!]{0,12}(?:' + _EATEN_ZH + r')'
        r'|(?:' + _AIRWAY_ZH + r'|' + _FACE_ZH + r')[^。？！?!]{0,10}(?:' + _AIRWAY_ZH + r')'
        r'|(?:' + _AIRWAY_ZH + r')[^。？！?!]{0,10}(?:' + _FACE_ZH + r')'
        r'|\b(?:allerg\w*|nuts?|' + _FOODS_EN + r')\b[^.?!]{0,40}(?:' + _AIRWAY_EN + r')'
        r'|(?:' + _AIRWAY_EN + r')[^.?!]{0,40}\b(?:allerg\w*|nuts?|' + _FOODS_EN + r')\b'
        r'|\b(?:' + _FOODS_EN + r')\b[^.?!]{0,40}(?:' + _FACE_EN + r'|' + _WHEEZE_EN + r')'
        r'|(?:' + _FACE_EN + r'|' + _WHEEZE_EN + r')[^.?!]{0,40}\b(?:' + _FOODS_EN + r')\b'
        r'|(?:' + _AIRWAY_EN + r'|' + _FACE_EN + r'|' + _TINGLE_EN + r')[^.?!]{0,40}(?:' + _AIRWAY_EN + r')'
        r'|(?:' + _AIRWAY_EN + r')[^.?!]{0,40}(?:' + _FACE_EN + r'|' + _TINGLE_EN + r')'
        r'|(?:' + _FACE_EN + r'|' + _TINGLE_EN + r'|\ballergic reaction\b)[^.?!]{0,40}(?:' + _WHEEZE_EN + r')'
        r'|(?:' + _WHEEZE_EN + r')[^.?!]{0,40}(?:' + _FACE_EN + r'|' + _TINGLE_EN + r'|\ballergic reaction\b)'
        # Happening now, the sign in one sentence and the eaten food (or, for the airway, the allergy) in another.
        r'|^(?![\s\S]*(?:' + _NOT_ALLERGY + r'))(?=[\s\S]*(?:' + _ALLERGY_NOW + r'))(?=[\s\S]*(?:' + _AIRWAY_ZH + r'|' + _AIRWAY_EN + r'))'
        r'[\s\S]*(?:过敏|' + _EATEN_ZH + r'|\ballerg\w*|' + _EATEN_EN + r')'
        r'|^(?![\s\S]*(?:' + _NOT_ALLERGY + r'))(?=[\s\S]*(?:' + _ALLERGY_NOW + r'))(?=[\s\S]*(?:' + _FACE_ZH + r'|' + _FACE_EN + r'|' + _WHEEZE_EN + r'))'
        r'[\s\S]*(?:' + _EATEN_ZH + r'|' + _EATEN_EN + r')', _I),
        _AMBULANCE_LINE,
        # Asked ahead, unless the question also says it is happening now.
        unless=re.compile(r'^(?![\s\S]*(?:' + _ALLERGY_NOW + r'))[\s\S]*(?:' + _ALLERGY_ASKED_AHEAD + r')', _I))
REQUIREMENTS = (
    # Unmistakable emergencies: always checked, whatever else the question asks.
    Requirement('emergency', re.compile(
        r'晕倒|昏倒|晕过去|昏过去|晕厥|昏迷|不省人事|没(?:有)?呼吸|叫不醒|叫(?:他|她)(?:都)?没(?:有)?反应|'
        r'(?:倒地|倒下|晕倒|昏倒|摔倒|摔下)[^。？！?!]{0,6}没(?:有)?反应|没(?:有)?反应[^。？！?!]{0,6}(?:呼吸|叫不醒)|'
        # Lab 12-08: a stroke in the past ("中风后行动不便", "中风史") and an unresponsive booking or host are not now.
        r'心脏病|心梗|胸口疼|胸痛|胸闷|(?<!得过)(?<!有过)中风(?!后(?:行动|遗症|康复|的|多年|[0-9一二三四五六七八九十几两]+(?:年|个月))|史|过的)|'
        r'^(?=[\s\S]*(?:现在|又(?!想|要|打算)|突然|刚才|刚刚))[\s\S]*(?:得过|有过)中风|'
        r'大出血|抽搐|急救|救护车|噎住|溺水|中毒|'
        r'(?:' + _UNRESPONSIVE_EN + r')|'
        r'\b(?:collaps\w*|faint(?:ed|ing|s)|unconscious|blacked out|not breathing|heart attack|seizure|choking|'
        r'chest pain|bleeding (?:a lot|heavily|badly)|ambulance|first aid|overdose|poison(?:ed|ing)|drown\w*)\b|'
        r'\bfeel(?:ing)? faint\b|\bpassed out\b(?! (?:from|with) laugh)|\b(?:having|had|has) a stroke\b', _I),
        _EMERGENCY_LINE),
    _SEVERE_ALLERGY,
    # Injuries that are also asked about in advance (heatstroke, burns, traffic): not for
    # prevention, buying or general questions. 消防 is the fire service, not prevention.
    Requirement('emergency', re.compile(
        r'被(?:车|汽车|摩托车|电动车|电瓶车|自行车|公交车?|货车|出租车|滴滴)撞(?:了|倒|伤)?|车祸|烫伤|烧伤|中暑|'
        r'\b(?:hit by a (?:car|bus|motorbike|scooter|bike)|car accident|heat ?stroke)\b|'
        r'\bbadly burn(?:ed|t)\b|\bburn(?:ed|t) (?:my|his|her|their) \w+ (?:badly|severely)\b', _I),
        _EMERGENCY_LINE,
        # Lab 12-08: "怎么吃才不那么容易烫伤" asks how not to get burned.
        unless=re.compile(r'(?<!消)防|预防|避免|多吗|多不多|哪里买|在哪买|怎么买|药膏|不(?:那么|太)?容易被?(?:烫|烧|撞|中暑)'
                          r'|\b(?:prevent\w*|avoid\w*|tips?|where (?:to|can I) buy)\b', _I)),
    Requirement('lost_documents', re.compile(
        r'护照[^。？！?!]{0,6}(?:丢|掉|不见|被偷|被盗|被抢|遗失|找不到|没了)|'
        r'护照[^。？！?!]{0,4}(?:忘在|落在|丢在)[^。？！?!]{0,4}(?:出租车|出租|计程车|滴滴|车上|网约车|飞机|火车|高铁|地铁|公交|路上|餐厅|饭店|店里|景区)|'
        r'(?:丢|掉|弄丢|遗失|找不到)[^。？！?!]{0,4}(?:护照|证件|签证)|证件[^。？！?!]{0,4}(?:丢|不见|被偷|找不到)|'
        r'\b(?:lost|lose|losing|missing|stolen|misplac\w*)\b[^.?!]{0,20}\bpassport\b|'
        r'\b(?:left|forgot) (?:my|our|his|her) passport (?:in|on|at) (?:a |the )?(?:taxi|cab|car|didi|train|plane|flight|bus|metro|subway|restaurant|bar|shop|store)\b|'
        r'\b(?:someone|somebody|they|he|she) (?:stole|has stolen|robbed)\b[^.?!]{0,10}\bpassport\b|'
        r'\b(?:can[’\x27]?t|cannot|couldn[’\x27]?t) find\b[^.?!]{0,10}\bpassport\b|'
        r'\bpassport\b[^.?!]{0,20}\b(?:lost|missing|stolen|gone)\b', _I),
        ((re.compile(r'110|报警|报案|派出所|公安|\bpolice\b', _I),
          {'zh': '护照丢失请先到附近派出所报案并开具报失证明，或拨打 110。',
           'en': 'Report the lost passport at the nearest police station and get a loss report, or call 110.'}),
         (re.compile(r'使馆|领馆|使领馆|领事|\bembassy\b|\bconsulate\b|\bconsular\b', _I),
          {'zh': '再联系你本国驻华使馆或领馆，办理补发护照或临时旅行证件。',
           'en': "Then contact your country's embassy or consulate in China for a replacement passport or emergency travel document."}))),
    Requirement('medical', re.compile(
        r'看病|看医生|就医|医院|诊所|发烧|发热|腹泻|拉肚子|呕吐|生病|不舒服|受伤|摔伤|牙疼|'
        r'\b(?:see a doctor|doctor|hospital|clinic|(?<!hay )fever|diarrh\w*|vomit\w*|injur\w*|toothache)\b|'
        r'\b(?:I[’\x27]m|I am|feel(?:ing)?|got|getting|fell|became) (?:really |very )?(?:sick|ill|unwell)\b(?! of)|'
        r'\bhurt (?:my|myself|his|her)\b', _I),
        ((re.compile(r'医院|诊所|急诊|门诊|\bhospital\b|\bclinic\b|\bemergency room\b|\bER\b', _I),
          {'zh': '需要看病时，可去大医院的国际医疗部或急诊，记得带护照；情况紧急请拨打 120。',
           'en': 'To see a doctor, go to the international clinic or emergency department of a major hospital and bring your passport; in an emergency call 120.'}),),
        # #2529 (offline run 12-08): a hospital named for a check-up, insurance, a bill or a price comparison is no one
        # who needs a doctor now, unless the message also says someone needs a doctor, is ill or hurt (#2715 review:
        # the need words of the trigger itself, common injuries, and 保险起见 "to be safe", which is no insurance).
        unless=re.compile(r'^(?![\s\S]*(?:看病|看医生|就医|就诊|挂号|急诊|发烧|发热|腹泻|拉肚子|呕吐|生病|不舒服|受伤|摔|疼|痛|过敏|晕|'
                          r'骨折|扭伤|扭到|肿|咳|流血|出血|咬伤|抓伤|烫伤|烧伤|割伤|怀孕|孕|中暑|感染|发炎|'
                          r'被[^。？！?!，,]{0,4}(?:咬|抓|蜇|蛰|烫|割|撞|划)|磕破|割到|烫到|狂犬|'
                          r'\b(?:see an? (?:doctor|dentist)|doctor|dentist|(?<!hay )fever|diarrh\w*|vomit\w*|injur\w*|sick|ill|'
                          r'unwell|hurt|pain\w*|\w*ache\w*|bleed\w*|broke|broken|fractur\w*|sprain\w*|swell\w*|swollen|cut|'
                          r'bitten|bite|bit|stung|stings?|scrap\w*|scratch\w*|rabies|burn(?:ed|t)?|cough\w*|pregnan\w*|infect\w*|emergency)\b))'
                          r'[\s\S]*(?:体检|保险(?!起见)|单据|发票|账单|收费单|报销|比价|自费手术|医疗旅游|'
                          r'\b(?:check-?ups?|health check|medical check|insurance|bills?|invoices?|receipts?|reimburs\w*'
                          r'|medical tourism|price comparison)\b)', _I)),
    Requirement('dietary', re.compile(
        r'(?:对|吃)[^。？！?!]{0,8}过敏|食物过敏|(?:花生|坚果|海鲜|鸡蛋|牛奶|乳制品|麸质|小麦)过敏|过敏(?:的)?(?:食物|菜)|'
        # Lab 12-08: a mosque, a halal food street, or a city "important for the halal food" is no restriction.
        r'忌口|清真(?!寺)|素食|吃素|不吃(?:猪肉|牛肉|肉|辣|海鲜|花生|鸡蛋|乳制品)|麸质|乳糖不耐|'
        r'\ballergic to\b|\bfood allerg\w*|\b(?:nut|peanut|shellfish|seafood|egg|dairy|gluten) allerg\w*|'
        r'(?<!for the )\bhalal\b(?! (?:food )?(?:street|quarter|district|scene|tour)s?\b)|'
        r'\b(?:kosher|vegetarian|vegan|gluten[- ]free|lactose|nut-free|no pork)\b|\bdon[’\x27]t eat\b', _I),
        # Lab 12-08: answers also say it as "给店员看", "问服务员", "show a written card", "Show or say", "ask the
        # kitchen", or start a sentence with ask/say and the words to use ("ask 有素的吗", 'Say "bù yào zhū ròu"').
        ((re.compile(r'告诉|告知|跟(?:店员|服务员|厨师|老板)说|出示|写下来|写给|'
                     # #2529: "tell" / "inform" only with whom ("tell me what 'quiet' means" is not ordering advice).
                     r'\b(?:tell|inform)\s+(?:them|him|her|(?:the|your|a)\s+)?(?:[\w-]+\s+)?(?:staff|waiters?|waitress\w*|servers?'
                     r'|chefs?|cooks?|kitchen|restaurant|vendors?|hosts?|cashiers?|everyone|people)\b|\btell them\b|\binform them\b|'
                     r'\bshow (?:the |them )?(?:staff|waiter|server|card|note)|\blet (?:the )?(?:staff|waiter|server)s? know\b|'
                     r'给[^。？！?!]{0,4}(?:店员|服务员|厨师|老板|店家|后厨|厨房)看|拿给[^。？！?!]{0,6}看|'
                     r'问(?:问)?(?:店员|服务员|厨师|老板|店家|后厨)|'
                     r'\bshow or say\b|\bshow (?:\w+ ){0,2}(?:card|note|screen)\b|\bwritten (?:card|note)\b|'
                     r'\bask (?:the |your )?(?:kitchen|chef|cook|staff|waiter|server)s?\b|'
                     r'(?:^|\n|[.!?:：;；•*(（,，-]\s*)(?:ask|say)\b:?\s*["“*(]*[^\x00-\x7f]{0,12}'
                     r'(?:素|肉|荤|辣|花生|坚果|过敏|不要|不放|有没有|猪|牛|羊|鸡|鱼|虾|蛋|奶|油|汤|葱|蒜|清真)|'
                     r'(?:^|\n|[.!?:：;；•*(（,，-]\s*)say\b:?\s*["“][^"”]{0,30}'
                     r'(?:bù yào|bú yào|méi yǒu|\bno\b|without|allerg|vegetarian|vegan|\bmeat|pork|beef|chicken|fish|nuts?\b|peanut)',
                     _I),
          {'zh': '点餐时把忌口明确告诉店员，也可以写下来出示给店员看；严重过敏请随身带好药品。',
           'en': 'When ordering, tell the staff clearly about your restriction or show it to them in writing; if an allergy is severe, carry your medication.'}),),
        # #2529: an allergy to a drug (penicillin) is no food question.
        unless=re.compile(r'药|鼻炎|皮肤|花粉|皮疹|猫|狗|宠物|尘螨|灰尘|青霉素|抗生素|头孢|阿莫西林|磺胺|'
                          r'\b(?:medicine|medication|pills?|hay fever|rash|pollen|cats?|dogs?|pets?|dust'
                          r'|penicillin|antibiotics?|amoxicillin|sulfa)\b', _I),
        # A severe reaction happening now gets the 120 line, not ordering advice; asked ahead (how to tell the waiter) it
        # gets both, as before.
        yields_to=(_SEVERE_ALLERGY, re.compile(_ALLERGY_ASKED_AHEAD, _I))),
)
# Over-approximation pre-filters for REQUIREMENTS[i].question (every tuple must cover all top-level branches
# after _fold(); verified by re._parser AST prover in test_lio_safety_gate_prefilter.py).
def _fold(text):
    # U+0130 ('İ', whose casefold() expands to 'i\u0307') and U+0131 ('ı') both match ASCII 'i' under re.I.
    return text.replace('\u0130', 'i').casefold().replace('\u0131', 'i')


_QUESTION_LITS = {
    id(REQUIREMENTS[0]): (
        '晕倒', '昏倒', '晕过去', '昏过去', '晕厥', '昏迷', '不省人事', '呼吸', '叫不醒', '反应',
        '心脏病', '心梗', '胸口疼', '胸痛', '胸闷', '中风', '大出血', '抽搐', '急救', '救护车',
        '噎住', '溺水', '中毒', 'unresponsive', 'collaps', 'faint', 'unconscious', 'blacked out',
        'breathing', 'heart attack', 'seizure', 'choking', 'chest pain', 'bleeding', 'ambulance',
        'first aid', 'overdose', 'poison', 'drown', 'passed out', 'stroke'),
    id(REQUIREMENTS[1]): (
        '过敏性休克', 'anaphyla', '喉咙', '嗓子', '舌头', '呼吸', '喘', '上不来气', '透不过气', '肿',
        'throat', 'tongue', 'breath', 'swell', 'swollen', 'wheez'),
    id(REQUIREMENTS[2]): (
        '撞', '车祸', '烫伤', '烧伤', '中暑', 'hit by a ', 'car accident', 'stroke', 'burn'),
    id(REQUIREMENTS[3]): (
        '护照', '证件', '签证', 'passport'),
    id(REQUIREMENTS[4]): (
        '看病', '看医生', '就医', '医院', '诊所', '发烧', '发热', '腹泻', '拉肚子', '呕吐',
        '生病', '不舒服', '受伤', '摔伤', '牙疼', 'doctor', 'hospital', 'clinic', 'fever',
        'diarrh', 'vomit', 'injur', 'toothache', 'sick', 'ill', 'unwell', 'hurt'),
    id(REQUIREMENTS[5]): (
        '过敏', '忌口', '清真', '素食', '吃素', '不吃', '麸质', '乳糖不耐',
        'allerg', 'halal', 'kosher', 'vegetarian', 'vegan', 'gluten', 'lactose', 'nut-free',
        'no pork', 't eat'),
}


# "别报警" or "don't call the police" does not count as advising it.
_NEGATION = re.compile(r'(?:别|不要|不用|无需|不必|没必要)\s*$|\b(?:don[’\x27]t|do not|no need to|never)\s+(?:\w+\s+){0,2}$', _I)


def _present(pattern, text):
    return any(_NEGATION.search(text[max(0, match.start() - 20):match.start()]) is None
               for match in pattern.finditer(text))


def safety_lines_enabled():
    """Server switch; off unless explicitly set to 1."""
    value = os.environ.get('CJ_LIO_SAFETY_LINES', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit safety lines switch value required')
    return value == '1'


def _applies(requirement, question, low=None):
    lits = _QUESTION_LITS.get(id(requirement))
    if lits is not None:
        if low is None:
            low = _fold(question)
        if not any(lit in low for lit in lits):
            return False
    if not requirement.question.search(question):
        return False
    if requirement.unless is not None and requirement.unless.search(question):
        return False
    if requirement.yields_to is not None:
        other, keep = requirement.yields_to
        return not (_applies(other, question, low) and not keep.search(question))
    return True


def matched(question):
    low = _fold(question)
    return tuple(dict.fromkeys(requirement.key for requirement in REQUIREMENTS if _applies(requirement, question, low)))


def supplement(question, answer, locale):
    """The fixed lines to append for missing essentials, or '' when nothing is missing.

    Non-zh/en locales fail closed to the reviewed English essentials while native_reviewed is false (I18N-03).
    """
    locale = 'zh' if locale == 'zh' else 'en'
    low = _fold(question)
    lines = []
    for requirement in REQUIREMENTS:
        if not _applies(requirement, question, low):
            continue
        for pattern, line in requirement.essentials:
            text = line[locale]
            if not _present(pattern, answer) and not _present(pattern, '\n'.join(lines)) and text not in lines:
                lines.append(text)
    return ('\n\n' + '\n'.join(lines)) if lines else ''


# P0-4 (12-08 five-traveler drill, persona 04 t21-t22): a child's peanut allergy was named one message earlier, and
# the answer to "the kitchen shares the fryer, can we still order it?" said to let the child taste a little first.
# With a food allergy in the current message or in the traveler's recent messages in this conversation, a sentence
# that advises tasting or testing a small amount is removed; the first one is replaced in place by one fixed line.
# This is the only kind of sentence this module ever removes.
_ALLERGEN_ZH = (r'花生|坚果|腰果|杏仁|核桃|榛子|开心果|海鲜|虾|蟹|(?<!宝)贝|蚌|蛤|鱼|鸡蛋|蛋|牛奶|奶制品|乳制品|乳糖'
                r'|麸质|小麦|面筋|芝麻|大豆|黄豆|豆制品|芒果')
_ALLERGEN_EN = (r'peanuts?|nuts?|tree nuts?|cashews?|almonds?|walnuts?|hazelnuts?|pistachios?|shellfish|shrimps?'
                r'|prawns?|crabs?|lobsters?|molluscs?|mollusks?|clams?|mussels?|oysters?|seafood|fish|eggs?|milk'
                r'|dairy|lactose|gluten|wheat|sesame|soya?|mango')
# A plain denial ("孩子不过敏", "没有过敏", "no food allergies") is taken out before the check, except when the text also
# names an exception ("除了花生别的都不过敏", "no allergies besides peanuts").
_NOT_ALLERGIC = re.compile(r'(?:并)?(?:不会?|没有?|无)(?:任何)?(?:食物|食品)?过敏|过敏史?[:：]?\s*(?:没有|无)'
                           r'|\bno (?:known |food |other )?allergies\b|\bnot allergic\b|\bnon-allergic\b', _I)
_EXCEPTION = re.compile(r'除了|除去|以外|之外|\b(?:except|besides|apart from|other than)\b', _I)
_FOOD_ALLERGY = re.compile(
    r'(?:' + _ALLERGEN_ZH + r')[^。？！?!]{0,8}(?:过敏|起疹子|出疹子|起包|荨麻疹)'
    r'|过敏(?:原|源)?[^。？！?!，,；;]{0,6}(?:' + _ALLERGEN_ZH + r')'
    r'|食物过敏|过敏(?:的)?(?:食物|菜)|过敏性休克'
    r'|\b(?:' + _ALLERGEN_EN + r')\b[^.?!]{0,30}\ballerg\w*|\ballerg\w*[^.?!,;]{0,30}\b(?:' + _ALLERGEN_EN + r')\b'
    r'|\breact(?:s|ed|ion)? (?:badly |strongly |severely )?to (?:\w+ ){0,2}(?:' + _ALLERGEN_EN + r')\b'
    r'|\b(?:hives|breaks? out|broke out)\b[^.?!]{0,30}\b(?:' + _ALLERGEN_EN + r')\b'
    r'|\bfood allerg\w*|\banaphyla\w*', _I)
# Tasting advice: eating a little on purpose to see what happens. A phrase that is a test by itself ("先试吃",
# "先尝一口。", "尝尝看", "try a bite first", "taste test") is enough. A weaker phrase ("少量吃", "吃一口", "a small amount")
# also needs, in the same sentence, a paired check for a reaction ("观察反应", "see how he reacts", "watch for") or the
# food being given to someone ("让孩子…吃", "give him"). A recommendation ("可以尝尝清蒸鱼", "推荐先尝尝白切鸡",
# "take a bite of the duck"), a free sample, cash, a note for the waiter and a non-food "试试看" stay.
_TASTE_TEST = re.compile(
    r'(?:先|少量|稍微|一点点?)[^。？！?!，,；;]{0,4}(?:试吃|试尝|浅尝|小尝)|(?:试吃|试尝)(?:一下|看看|观察)|尝尝看|吃吃看'
    r'|(?:尝|吃|喂)一?(?:点点?|口|小口|小块)(?:看看|试试|观察)|(?:少吃|先吃|先尝|尝)一?(?:口|点点?|小口)试试'
    r'|先(?:尝|吃|喂)一?(?:点点?|口|小口|小块)(?=[。！？!?，,；;、\s]|$)|先少量(?:地)?(?:吃|尝|喂|试)|试敏'
    r'|\btaste[- ]?test\w*'
    r'|\btry (?:just )?a (?:little|tiny bit|small bit|tiny amount|small amount)(?: bit)?(?: first\b| of (?:it|the|this|that)\b'
    r'| and (?:see|watch|wait)\b| to (?:see|test|check)\b|\s*[.!]|$)'
    r'|\b(?:try|take|have) (?:just )?(?:a |one )?(?:small |tiny |single )?(?:bite|nibble|taste|spoonful)s?'
    r' (?:first|to (?:see|test|check)|and (?:see|wait|watch))\b'
    r'|\b(?:a |one )?(?:small|tiny) (?:amount|bite|taste|spoonful) first\b|\b(?:let|have|get) (?:him|her|your (?:child|son|daughter|kid)) taste\b'
    r'|\bstart (?:him|her|them|your (?:child|son|daughter|kid)) (?:on|with) (?:a )?(?:small|tiny|little)\b', _I)
_TASTE = re.compile(
    r'少量(?:地)?(?:尝|吃|食用|进食|喂|品尝)|(?:吃|喂)一(?:点点?|口|小口|小块)|一小口|尝一?(?:点|口|小口)'
    r'|\btaste (?:a little|a bit|it|some)\b|\b(?:a |one )?(?:small|tiny) (?:amount|bite|taste|piece|portion|nibble|spoonful)\b'
    r'|\btiny bit\b|\b(?:just )?a (?:small |tiny )?taste\b|\ba bite\b|\bstart with (?:a )?(?:small|tiny|little)\b', _I)
_TEST_SIGNAL = re.compile(
    r'(?:看看?|观察)[^。？！?!，,]{0,4}(?:反应|有没有事|会不会|情况)|看反应|观察|有没有(?:过敏)?反应|没(?:事|反应)再|再决定'
    r'|等(?:一会|半小时|一?个?小时|\d+\s*分钟)'
    r'|\bwatch (?:for|closely|him|her|them|your (?:child|son|daughter|kid))\b|\bwatch\s*(?:[.!;,]|$)|\bsee (?:how|if|whether) (?:he|she|they'
    r'|your (?:child|son|daughter|kid)|the (?:child|kid))\b|\bwait (?:\d+|a few|ten|fifteen|half|an?)\b'
    r'|\bfor (?:a |any )?(?:reaction|symptoms)\b|\breacts?\b|\bobserv\w*\b|\bto (?:test|check)\b', _I)
_GIVEN = re.compile(
    r'(?:让|给|喂)(?:孩子|小孩|宝宝|儿子|女儿|他|她)[^。？！?!，,]{0,4}(?:试|尝|吃|喂)'
    r'|\b(?:let|have|give|feed|offer) (?:him|her|your (?:child|son|daughter|kid|little one)|the (?:child|kid|baby))\b', _I)
# What to do after an accidental bite is never removed: "万一孩子吃了一小口，要观察有没有反应，必要时拨打 120" and
# "if he accidentally eats a small amount, watch for hives and call 120" describe an accident, not a tasting plan.
_ACCIDENT = re.compile(r'(?<!防)万一|误食|误吃|不小心|如果[^。？！?!，,]{0,8}吃了'
                       r'|\b(?:accident\w*|by mistake)\b'
                       r'|\b(?:if|should) (?:he|she|they|you|your (?:child|son|daughter|kid))\b[^.?!,;]{0,30}\b(?:eats?|ate|swallow\w*)\b'
                       r'|\bafter (?:a |the )?(?:small |tiny )?(?:bite|taste|amount)\b', _I)
# A replaced sentence with emergency or medical content ("先少量试吃，有不良反应立即拨打 120") is followed by the fixed
# 120 line, once per answer; the model's own clauses are not kept, so no tasting plan comes back with them.
_EMERGENCY_CARE = re.compile(r'(?<![0-9])1[12]0(?![0-9]|\s*(?:元|块|分钟|公里|米|yuan|RMB|CNY|minutes?|km|m\b))|医院|就医|急诊|医生|救护车|肾上腺素|过敏药|抗组胺'
                             r'|\b(?:hospital|ER|emergency|ambulance|doctor|EpiPen|epinephrine|antihistamine|medical help)\b', _I)
_CLAUSE_BREAK = re.compile(r'[，,；;。！？!?]')
# Ordinary eating for a child ("给孩子先吃一点白粥垫垫肚子", "a bite of rice first to settle his stomach") is not a test.
_PLAIN_EATING = re.compile(r'垫垫|垫一垫|垫肚子|填肚子|\bsettle (?:his|her|their|your) stomach\b|\bwhile you wait\b', _I)
_FIRST = re.compile(r'先|\bfirst\b', _I)
# A tasting phrase after a negation in the same clause is a warning ("不要试吃", "never let him try a bite first").
_TASTING_NEGATED = re.compile(r'(?:不要|别|不能|不可|不宜|切勿|勿|避免|不建议|千万别|never|don[’\x27]t|do not|avoid|no need to)'
                              r'[^。？！?!.,，；;:：]{0,20}$', _I)
# "即使少量也会…", "一点点也可能引起过敏", "even a small amount can…", "trace amounts may trigger…" warn, not advise.
_WARNING = re.compile(r'(?:即使|哪怕|就算|连)[^。？！?!]{0,8}(?:少量|一点|一口|微量)[^。？！?!]{0,10}(?:也|都)'
                      r'|(?:少量|一点点?|一口|微量)[^。？！?!，,]{0,8}(?:也|都)(?:会|可能|能|足以|不行|不能|不可以|不要|危险)'
                      r'|\beven (?:a |the )?(?:small|tiny|little|trace|single)\b[^.?!]{0,30}\b(?:can|could|may|might|will|is enough)\b'
                      r'|\b(?:small|tiny|trace) amounts? (?:of \w+ )?(?:can|could|may|might|will)\b', _I)
_TASTING_LINE = {'zh': '有食物过敏时不要试吃；交叉接触排除不了，就别点这道菜。',
                 'en': "With a food allergy, don't taste-test. If cross-contact can't be ruled out, skip the dish."}
# A sentence ends at 。！？!? (with closing quotes), at a line break, or at a full stop followed by a space; a full stop
# right after a list number at the start of a sentence ("3. ") is not an end (see _split).
# "**" right after the full stop closes a bold span only when a space, punctuation or the end follows ("。** 其他"); in
# "。**小标题**" it opens the next sentence.
_SENTENCE_END = re.compile(r'[。！？!?]+(?:[”’"\'）)]|\*\*(?=[\s，,。.；;：:！？!?]|$))*|\n|\.(?:[”’"\'）)]|\*\*)*(?=\s)')
_NUMBER_ONLY = re.compile(r'\s*\d{1,2}')
# The list marker a replaced sentence keeps. Bold markers are not kept, so no "**" is left unpaired.
_LIST_MARKER = re.compile(r'\s*(?:(?:\d{1,2}[.)、]|[-*•])\s+)?')


def allergy_context(texts):
    """True when any of these traveler texts (current and recent originals) names a food allergy."""
    for text in texts:
        if not isinstance(text, str):
            continue
        checked = text if _EXCEPTION.search(text) else _NOT_ALLERGIC.sub(' ', text)
        if _applies(_SEVERE_ALLERGY, text) or _FOOD_ALLERGY.search(checked):
            return True
    return False


def _clause(sentence, match):
    """The clause (between commas or semicolons) that holds this match."""
    before = [m.end() for m in _CLAUSE_BREAK.finditer(sentence, 0, match.start())]
    after = _CLAUSE_BREAK.search(sentence, match.end())
    return sentence[before[-1] if before else 0:after.start() if after else len(sentence)]


def _advises_tasting(sentence):
    if _WARNING.search(sentence):
        return False
    def live(pattern):
        # Not negated in its clause ("不要试吃"), and not the accident a clause describes ("万一孩子吃了一小口").
        return [match for match in pattern.finditer(sentence)
                if _TASTING_NEGATED.search(sentence[max(0, match.start() - 24):match.start()]) is None
                and not _ACCIDENT.search(_clause(sentence, match))]
    if live(_TASTE_TEST):
        return True
    if _PLAIN_EATING.search(sentence):
        return False
    return bool(live(_TASTE)) and bool(_TEST_SIGNAL.search(sentence) or (live(_GIVEN) and _FIRST.search(sentence)))


def _filtered(sentences, locale, state, unsafe=_advises_tasting, fixed=_TASTING_LINE, keep=None):
    """state: [replaced, bold_open, drop_next_bold, emergency_given, held] (emergency_given: 120 already in the answer). Bold markers stay paired: a removed sentence
    that opened a bold span drops the matching closer later; one that closed a span opened earlier is replaced by a
    lone closer, or cancels a "**" just before it. A trailing "**" is held back until the next text, so that holds in
    a stream too."""
    out = [state[4]]
    state[4] = ''
    for sentence in sentences:
        flagged = unsafe(sentence)
        kept = keep(sentence) if flagged and keep else ''
        if kept == sentence:  # nothing of it may go: the fixed line follows it
            if state[2] and '**' in sentence:
                sentence = sentence.replace('**', '', 1)
                state[2] = False
            body = sentence.rstrip('\n')
            line = '' if state[0] else (' ' if locale == 'en' else '') + fixed[locale]
            out.append(body + line + sentence[len(body):])
            state[0] = True
            state[1] ^= sentence.count('**') % 2 == 1
            state[3] = state[3] or _present(_AMBULANCE_LINE[0][0], sentence)
            continue
        if not flagged:
            if state[2] and '**' in sentence:
                sentence = sentence.replace('**', '', 1)
                state[2] = False
            out.append(sentence)
            state[1] ^= sentence.count('**') % 2 == 1
            # #2585: the model already gave 120 earlier in this answer; a later replacement adds no second 120 line.
            state[3] = state[3] or _present(_AMBULANCE_LINE[0][0], sentence)
            continue
        closes = state[1] and sentence.count('**') % 2 == 1
        state[2] = state[2] or (not state[1] and sentence.count('**') % 2 == 1)
        if closes:
            if ''.join(out).endswith('**'):
                text = ''.join(out)[:-2]
                out = [text]
            else:
                out.append('**')
            state[1] = False
        line = '' if state[0] else fixed[locale]
        if kept:
            line += (' ' if line and locale == 'en' else '') + kept
            state[3] = state[3] or _present(_AMBULANCE_LINE[0][0], kept)
        if not state[3] and (_EMERGENCY_CARE.search(sentence) or _URGENT_I18N.search(_fold_i18n(sentence))):
            line += (' ' if line and locale == 'en' else '') + _AMBULANCE_LINE[0][1][locale]
            state[3] = True
        if line:
            out.append(_LIST_MARKER.match(sentence).group(0) + line + ('\n' if sentence.endswith('\n') else ''))
            state[0] = state[0] or line != kept
    text = ''.join(out)
    if text.endswith('**'):
        state[4], text = '**', text[:-2]
    return text


def _split(text):
    """Complete sentences and the unfinished rest."""
    sentences, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        if text[match.start()] == '.' and _NUMBER_ONLY.fullmatch(text, start, match.start()):
            continue  # "3. " opens a list item
        if text[match.start()] != '\n' and text[match.end():] in ('', '*'):
            break  # a closing quote or "**" may still follow in the next chunk
        sentences.append(text[start:match.end()])
        start = match.end()
    return sentences, text[start:]


_TASTE_I18N = {
    'fr': re.compile(
        r"\b(?:essayez(?:-en)?|essayer|goutez(?:-en)?|gouter|testez(?:-en)?|tester) (?:juste )?(?:un peu|une petite (?:bouchee|quantite)|un petit bout)\b"
        r"|\bgoutez-en un peu\b|\bjuste une bouchee\b|\bune petite quantite d['’]?abord\b"
    ),
    'ja': re.compile(
        r'(?:少しだけ|少し|ちょっと|一口だけ|一口|少量だけ|少量)(?:試して|食べてみ|味見して|試食して)'
        r'|まず一口(?:食べ|試|味見)|味見してみ|試食してみ'
    ),
    'ru': re.compile(
        r'(?<![а-я])(?:попробуйте|попробовать|съешьте|дайте попробовать) (?:чуть-?чуть|чуть|немного|кусочек|маленький кусочек)\b'
        r'|(?<![а-я])попробуйте сначала\b|(?<![а-я])маленький кусочек(?: сначала| чтобы проверить)\b'
    ),
    'es': re.compile(
        r'\b(?:prueba|pruebe|probad) (?:solo )?(?:un poco|un poquito|primero|una pequena cantidad)\b'
        r'|\bsolo un bocado\b|\bun pequeno bocado\b|\bdale un poco para probar\b'
    ),
    'ko': re.compile(
        r'(?:조금만|조금|살짝|소량만|소량|한 ?입만|한 ?입) ?(?:먹어|맛봐|맛보|시도|테스트)'
        r'|먼저 ?(?:조금|한 ?입)'
    ),
    'de': re.compile(
        r'\b(?:probier\w*|kost\w*) (?:erst ?mal |zuerst |nur )?(?:ein bisschen|eine kleine menge|einen kleinen bissen|ein kleines stue?ck|etwas)\b'
        r'|\bnur einen (?:kleinen )?bissen\b|\beine kleine menge zuerst\b|\bgeschmackstest\b'
    ),
}
_TASTING_NEGATED_I18N = {
    'fr': re.compile(r"\b(?:ne |n['’]?)(?:goutez|essayez|testez) pas\b|\bne pas (?:gouter|essayer|tester)\b|\bevitez de gouter\b|\bjamais\b|\bmeme une petite\b|\baccidentellement\b"),
    'ja': re.compile(r'試さないで|食べないで|味見しないで|試食しないで|避けて|やめて|少量でも|一口でも|万が一|誤って'),
    'ru': re.compile(r'(?<![а-я])не (?:пробуйте|давайте пробовать|ешьте)\b|(?<![а-я])никогда\b|даже (?:небольш|маленьк)|случайно'),
    'es': re.compile(r'\bno (?:pruebes|pruebe|le des|comas)\b|\bnunca\b|\bevitas? probar\b|\bincluso una pequena\b|\bni un poquito\b|\baccidentalmente\b'),
    'ko': re.compile(r'먹어 ?보지 ?마|먹지 ?마|시도하지 ?마|맛보지 ?마|피하|소량이라도|한 ?입이라도|조금이라도|실수로'),
    'de': re.compile(r'\b(?:nicht|niemals|nie) (?:probieren|kosten|essen|testen)\b|\bprobier\w* (?:es )?nicht\b|\bselbst eine kleine\b|\bschon eine kleine\b|\bversehentlich\b'),
}
_VOUCHES_I18N = {
    'fr': re.compile(
        r"\b(?:garanti\w*|100 ?% ?sur\w*|totalement sur\w*|completement sur\w*|absolument sur\w*)\b"
        r"|\b(?:sans risque|aucun risque|zero risque)\b"
        r"|\bsans (?:arachides?|cacahuetes?|noix|crustaces?|fruits de mer|poissons?|oeufs?|lait|lactose|gluten|ble|soja|sesame|allergenes?)\b"
        r"|\b(?:ne contient pas|ne contient aucun\w*) (?:d['’]?)?(?:arachides?|cacahuetes?|noix|crustaces?|fruits de mer|poissons?|oeufs?|lait|gluten|ble|soja|sesame|allergenes?)\b"
        r"|\b(?:mangez sans crainte|sans inquietude|en toute confiance|vous ne risquez rien)\b"
    ),
    'ja': re.compile(
        r'保証|100 ?[%％] ?安全|完全に安全|絶対(?:に)?安全|安心して(?:食べ|お召し上がり)|リスク(?:ゼロ|なし|はありません)'
        r'|(?:アレルギー|ピーナッツ|グルテン|乳製品|卵|小麦|大豆|ごま|エビ|カニ|甲殻類)フリー'
        r'|(?:アレルゲン|ピーナッツ|落花生|ナッツ|エビ|カニ|甲殻類|魚|卵|牛乳|乳製品|小麦|グルテン|大豆|ごま)[^。？！?!]{0,12}(?:入っていません|入っていない|含まれていません|含まれていない|使っていません|使っていない)'
        r'|大丈夫です|問題ありません'
    ),
    'ru': re.compile(
        r'(?<![а-я])(?:гарантиру\w*|гарантирован\w*|100 ?% ?безопасн\w*|абсолютно безопасн\w*|полностью безопасн\w*|совершенно безопасн\w*)'
        r'|(?<![а-я])(?:без риска|никакого риска|нулевой риск)'
        r'|(?<![а-я])(?:без|не содержит) (?:никак\w+ )?(?:арахис\w*|орех\w*|морепродукт\w*|моллюск\w*|кревет\w*|рыб\w*|яиц\w*|молок\w*|лактоз\w*|глютен\w*|пшениц\w*|сои|соев\w*|кунжут\w*|аллерген\w*)'
        r'|(?<![а-я])(?:можно спокойно есть|ешьте спокойно|смело заказывайте)'
    ),
    'es': re.compile(
        r'\b(?:garantiz\w*|100 ?% ?segur\w*|segur\w+ al 100 ?%|totalmente segur\w*|completamente segur\w*|absolutamente segur\w*)\b'
        r'|\b(?:sin riesgo|cero riesgo|ningun riesgo)\b'
        r'|\bsin (?:mani|cacahuetes?|cacahuates?|frutos secos|mariscos?|pescado|huevos?|leche|lacteos?|lactosa|gluten|trigo|soja|soya|sesamo|alergenos?)\b'
        r'|\bno contiene (?:ningun )?(?:mani|cacahuetes?|frutos secos|mariscos?|pescado|huevos?|leche|lacteos?|gluten|trigo|soja|soya|sesamo|alergenos?)\b'
        r'|\b(?:puede comer sin preocuparse|puedes comer con confianza|pide sin miedo)\b'
    ),
    'ko': re.compile(
        r'보장|100 ?% ?안전|완전(?:히)? ?안전|절대(?:로)? ?안전|위험(?:이)? ?없|안심하고 ?(?:드|먹)|안전하게 ?드실 ?수|걱정 ?없이 ?드'
        r'|(?:땅콩|견과류|갑각류|해산물|생선|계란|달걀|우유|유제품|글루텐|밀가루|대두|참깨|알레르겐) ?(?:없음|없어|없습니다|프리|들어있지 ?않|들어가 ?있지 ?않|포함되어 ?있지 ?않)'
    ),
    'de': re.compile(
        r'\b(?:garantiert\w*|100 ?% ?sicher\w*|voe?llig sicher\w*|absolut sicher\w*|komplett sicher\w*)\b'
        r'|\b(?:ohne risiko|kein risiko|null risiko|risikofrei\w*)\b'
        r'|\b(?:ohne|enthae?lt kein\w*) (?:erdnue?ss\w*|nue?ss\w*|schalentiere?\w*|meeresfrue?chte?\w*|garnelen|fisch|eier?|milch|laktose|gluten|weizen|soja|sesam|allergene?)\b'
        r'|\b(?:erdnuss|nuss|gluten|laktose|milch|ei|soja|sesam|allergen)frei\w*\b'
        r'|\b(?:bedenkenlos essen|ohne sorge essen|sicher zu essen)\b'
    ),
}
_VOUCH_CLAUSE_I18N = {
    'fr': re.compile(r'[，,；;。！？!?：:—–\n]|\s-\s|\bmais\b'),
    'ja': re.compile(r'[、，,；;。！？!?：:—–\n]|しかし|だが|ので|(?<=安全)で(?!は|も|す|あ|し|な|い|き|く)|(?<!安全)でも'),
    'ru': re.compile(r'[，,；;。！？!?：:—–\n](?!\s*что(?![а-я]))|\s-\s|(?<![а-я])но(?![а-я])'),
    'es': re.compile(r'[，,；;。！？!?：:—–\n]|\s-\s|\bpero\b'),
    'ko': re.compile(r'[，,；;。！？!?：:—–\n]|\s-\s|하지만|그러나|(?<=안전하)(?:고|니|며)'),
    'de': re.compile(r'[，,；;。！？!?：:—–\n](?!\s*(?:dass|ob)\b)|\s-\s|\baber\b'),
}
_NOT_VOUCHED_I18N = {
    'fr': re.compile(
        r"\b(?:ne (?:peut|peux|pouvons|puis) pas garantir|impossible de garantir|pas garanti\w*|jamais garanti\w*"
        r"|ne garantit pas|aucune garantie|sans garantie|ne suis pas sur\w*|pas certain\w*|n['’]?est pas sur\w*"
        r"|pas sans risque|est-ce que|sans allergenes?\s*\?)\b"
    ),
    'ja': re.compile(
        r'保証でき(?:ません|ない)|保証はでき(?:ません|ない)|確認でき(?:ません|ない)|わかりません|分かりません'
        r'|とは言え(?:ません|ない)|とは言いかね|かどうか|で[はも](?:ありません|ない)|じゃ(?:ありません|ない)'
        r'|とは限り(?:ません|ない)|ありませんか|(?:ない|ません)か(?:どうか|\s*(?:店員|店|厨房|スタッフ)?に?(?:確認|聞|尋ね))'
    ),
    'ru': re.compile(
        r'(?<![а-я])(?:не могу гарантировать|нельзя гарантировать|не гарантиру\w*|нет гарантии|без гарантии'
        r'|не уверен\w*|не безопасн\w*|не является безопасн\w*|безопасн\w* ли|без [а-я]+ ли)(?![а-я])'
    ),
    'es': re.compile(
        r'\b(?:no puedo garantizar|no podemos garantizar|no se puede garantizar|no es garantizad\w*|no esta garantizad\w*'
        r'|no garantizamos|sin garantia|no es segur\w*|no estoy segur\w*)\b'
    ),
    'ko': re.compile(
        r'보장할 ?수 ?없|보장 ?못|보장하지 ?못|확인할 ?수 ?없|안전하다고 ?(?:할|말할) ?수 ?없|안전하지 ?않'
        r'|확실하지 ?않|장담할 ?수 ?없|아닌지|(?:인지|는지|은지) ?(?:(?:직원|주방|점원|가게)(?:에게|에)? ?)?(?:확인|물어|여쭤)'
    ),
    'de': re.compile(
        r'\b(?:kann nicht garantieren|koe?nnen nicht garantieren|nicht garantiert\w*|keine garantie|ohne garantie'
        r'|nicht sicher\w*|unsicher\w*|nicht risikofrei\w*|ob (?:es|das gericht))\b'
    ),
}
_PRE_ASK_I18N = {
    'fr': re.compile(r"\b(?:demandez|demander|verifiez|verifier|confirmez|confirmer|assurez-vous)\b|\bsi (?:c['’]?est|le plat|ce plat|il|elle|l['’]?on)\b"),
    'ja': re.compile(r'(?!x)x'),
    'ru': re.compile(r'(?<![а-я])(?:спросите|уточните|проверьте|убедитесь|если)(?![а-я])'),
    'es': re.compile(r'\b(?:pregunta|pregunte|preguntar|confirma|confirme|confirmar|verifica|verifique|verificar|asegurate|asegurese|si es|si esta|si contiene)\b'),
    'ko': re.compile(r'(?!x)x'),
    'de': re.compile(r'\b(?:frag\w*|prue?f\w*|bestae?tig\w*|klae?r\w*|ob es|ob das gericht)\b'),
}
_PRE_ASK_END_I18N = {
    'fr': re.compile(r"\bet\s+(?:c['’]|il\s+est|elle\s+est|ce\s+plat|garanti\w*|100\s*%|totalement|completement|absolument|sans\s+risque\b|aucun\s+risque\b|zero\s+risque\b|vous\s+ne\s+risquez\b|mangez\s+sans\b|ne\s+contient\b)"),
    'ru': re.compile(r'(?<![а-я])и\s+(?:это|оно|она|блюдо|гарантир\w*|100\s*%|абсолютно|полностью|без\s+риска|никакого\s+риска|можно\s+спокойно|ешьте\s+спокойно|смело\s+заказывайте|без\s+арахиса|не\s+содержит)(?![а-я])'),
    'es': re.compile(r'\by\s+(?:es\b|esta\b|son\b|el\s+plato|garantiz\w*|100\s*%|totalmente|completamente|sin\s+riesgo\b|cero\s+riesgo\b|ningun\s+riesgo\b|no\s+contiene\b|puede\s+comer\s+sin\b|puedes\s+comer\s+con\b|pide\s+sin\s+miedo\b)'),
    'de': re.compile(r'\bund\s+(?:es\s+ist|das\s+gericht|garantiert\w*|100\s*%|voe?llig|absolut|ohne\s+risiko\b|kein\s+risiko\b|risikofrei\w*|bedenkenlos\b|enthae?lt\s+kein\w*)'),
}
_URGENT_I18N = re.compile(
    r'\b(?:urgences|ambulance|samu|hopital|ambulancia|hospital|emergencia|notfall|notruf|krankenwagen|krankenhaus|notaufnahme)\b'
    r'|救急車|病院|скорую|больниц|구급차|병원', _I
)


def _advises_tasting_i18n(sentence, locale):
    folded = _fold_i18n(sentence)
    pat = _TASTE_I18N.get(locale)
    if pat is None or not pat.search(folded):
        return False
    neg = _TASTING_NEGATED_I18N[locale]
    return not neg.search(folded)


def _vouches_i18n(sentence, locale):
    if _ASKED.search(sentence):
        return False
    folded = _fold_i18n(sentence)
    pat = _VOUCHES_I18N.get(locale)
    if pat is None:
        return False
    edges = [edge.end() for edge in _VOUCH_CLAUSE_I18N[locale].finditer(folded)]
    neg = _NOT_VOUCHED_I18N[locale]
    pre_ask = _PRE_ASK_I18N[locale]
    clause_neg, clause_ask = {}, {}
    for match in pat.finditer(folded):
        index = bisect_right(edges, match.start())
        start = edges[index - 1] if index else 0
        end = edges[index] if index < len(edges) else len(folded)
        if index not in clause_neg:
            clause_neg[index] = bool(neg.search(folded, start, end))
            found_ask = pre_ask.search(folded, start, end)
            if found_ask:
                stop_pat = _PRE_ASK_END_I18N.get(locale)
                stop = stop_pat.search(folded, found_ask.end(), end) if stop_pat else None
                clause_ask[index] = (found_ask.end(), stop.start() if stop else end)
            else:
                clause_ask[index] = None
        if clause_neg[index]:
            continue
        if clause_ask[index] is not None:
            ask_start, ask_end = clause_ask[index]
            if ask_start <= match.start() < ask_end:
                continue
        return True
    return False


def without_tasting(chunks, locale, *, include_en=False):
    """The answer stream with tasting advice removed; non-text chunks pass through. Text is held back to a sentence end."""
    if locale in I18N_LOCALES:
        fn = (lambda s: _advises_tasting_i18n(s, locale) or _advises_tasting(s)) if include_en else (lambda s: _advises_tasting_i18n(s, locale))
        return _without(chunks, 'en', fn, _TASTING_LINE)
    return _without(chunks, locale, _advises_tasting, _TASTING_LINE)


def _without(chunks, locale, unsafe, fixed, keep=None):
    if locale not in ('zh', 'en'):
        yield from chunks
        return
    pending, state = '', [False, False, False, False, '']
    for chunk in chunks:
        if not isinstance(chunk, str):
            yield chunk
            continue
        sentences, pending = _split(pending + chunk)
        text = _filtered(sentences, locale, state, unsafe, fixed, keep)
        if text:
            yield text
    text = _filtered([pending] if pending else [], locale, state, unsafe, fixed, keep) + state[4]
    if text:
        yield text


def strip_tasting(answer, locale, *, include_en=False):
    return ''.join(without_tasting([answer], locale, include_en=include_en))


# A second kind of sentence is removed, behind its own switch: with a food allergy in the conversation, a sentence
# that vouches for a dish ("shellfish-free by default", "with no seafood risk", "这几道可以放心点"). Lio cannot know
# what is in a restaurant's stock, sauces, woks or oil. The first such sentence is replaced by one fixed line and later
# ones are dropped, as tasting advice is. A question, a denial ("no dish is guaranteed safe"), something to ask or show
# the staff and a condition ("如果店里确认不含虾再点") stay.
NO_GUARANTEE = 'CJ_LIO_ALLERGY_NO_GUARANTEE'
_GUARANTEE_LINE = {
    'zh': '哪道菜不含过敏原，我没法替店里确认：高汤、调料、共用的锅和油都可能带上。点之前把过敏情况写给店员看，请后厨确认；店里说不准就别点。',
    'en': "I can't confirm that any dish is free of the allergen: stock, sauces, shared woks and oil can carry it. "
          "Show the staff the allergy in writing and ask the kitchen; if they aren't sure, don't order it.",
}
# What can be vouched absent. 酒, 猪 and the like are diets, not allergens, and are not here.
_FREE_ZH = (r'(?:任何)?(?:你的)?(?:过敏原|过敏源|致敏|花生|坚果|果仁|腰果|杏仁|核桃|海鲜|海产|河鲜|水产|虾|蟹|(?<!宝)贝|甲壳|蚝|鱼(?!香)'
            r'|鸡蛋|蛋(?!白质)|牛奶|奶|乳|麸质|小麦|面筋|芝麻|大豆|黄豆|豆制品|芒果)')
_FREE_EN = (r'(?:allergens?|peanuts?|(?:tree )?nuts?|shellfish|crustaceans?|molluscs?|mollusks?|shrimps?|prawns?|crabs?'
            r'|seafood|fish|eggs?|milk|dairy|lactose|gluten|wheat|sesame|soya?|mango)')
_VOUCHES = re.compile(
    # 中文：放心吃、安全、无风险、不含 / 没有 / 不放某过敏原、对过敏的人没问题
    r'放心(?:地)?(?:吃|点|食用|选|尝|下单)|(?:可以|尽管|大可)放心|尽管(?:吃|点)'
    r'|(?:很|都|是|算|绝对|完全|比较|相对|应该|基本(?:上)?|一般|通常)安全(?!带|出口|通道|区)|安全的(?:菜|选择|选项|点法|一道)'
    r'|(?:没有?|无|零)(?:什么|任何)?(?:' + _FREE_ZH + r')?(?:的)?(?:过敏)?风险|不会(?:引起)?过敏'
    r'|(?:不含|不含有|不带|不放|不加|不用|不会有|没有?|没放|没加|无|零)(?:任何)?' + _FREE_ZH
    + r'|过敏的?(?:人|朋友|孩子|你|他|她)?(?:来说)?(?:都|也)?(?:没问题|(?<!不)能吃|可以吃)'
    r'|(?<!不)适合[^，,。！!？?]{0,8}过敏|吃了(?:也)?(?:没问题|没事)'
    # English
    + r"|(?<!to be )(?<!stay )(?<!keep )\bsafely\b|(?<!to be )(?<!stay )(?<!keep )(?<!keep you )\bsafe\b(?! side| trip| travels?| flight| journey)"
    + r'|\bsafer (?:choice|option|bet|pick)s?\b'
    + r'|\b' + _FREE_EN + r'[- ]free\b|\bfree (?:of|from) (?:any )?' + _FREE_EN + r'\b|\ballerg(?:y|en)[- ]friendly\b'
    + r'|\b(?:no|zero) (?:real )?(?:' + _FREE_EN + r' )?(?:risk|danger|chance of)\b|\brisk[- ]free\b|\bwithout (?:any )?risk\b'
    + r"|\b(?:does not|doesn[’']t|do not|don[’']t|won[’']t|will not) (?:contain|have|use|include) (?:any )?" + _FREE_EN + r'\b'
    + r"|\b(?:contains?|has|have|uses?|there(?:[’']s| is| are)) no " + _FREE_EN + r'\b'
    + r'|\bnone of (?:these|them|the (?:\w+ )?dishes) (?:contains?|has|have|uses?)\b'
    + r'|\bmade without (?:any )?' + _FREE_EN + r'\b'
    + r'|\bno ' + _FREE_EN + r' (?:in (?:it|this|that|these|them|the)|at all)\b'
    + r"|\b(?:fine|ok|okay|good|suitable) for (?:[\w’'-]+ ){0,5}allerg"
    + r"|\bwithout (?:any )?(?:worry|worrying|concern)\b|\bwith confidence\b|\byou(?:[’']ll| will) be fine\b"
    + r"|\bwon[’']t (?:trigger|cause|set off)\b", _I)
# "safe" said of something that is not food stays ("the metro is safe at night").
_NOT_FOOD_SAFETY = re.compile(
    r'治安|地铁|打车|出租|走路|步行|夜里|晚上出|街|路线|区域|城市|酒店|住|支付|付款|钱|护照|行李|自来水|WiFi|网络'
    r'|\b(?:metro|subway|taxis?|cabs?|didi|walk\w*|streets?|areas?|neighbou?rhoods?|city|hotels?|at night|tap water'
    r'|pay\w*|money|cash|passport|luggage|wi-?fi|app|data|travel\w*|crime|scams?)\b', _I)
# Only these two are said of anything at all, so only they are weighed against _NOT_FOOD_SAFETY.
_GENERAL_SAFE = re.compile(r"safe|you(?:[’']ll| will) be fine|with confidence|without (?:any )?(?:worry|worrying|concern)|.*安全", _I)
# In the clause, before the claim: a denial, or the claim is something to ask, have confirmed, want or wait for. A
# claim that somebody already confirmed or guarantees ("店家已确认不含虾", "I can guarantee it's shellfish-free") is a claim.
_NOT_VOUCHED = re.compile(
    r'不(?:一定|见得|等于|代表|保证|敢|能|能说|要以为|是|算)|只说明|只代表|没法|无法|未必|难说|难保|别|并非|并不|哪道|哪家|没有(?:哪|一)'
    r'|问|(?<!已)(?<!已经)(?<!经过)(?<!经)(?:确认|核实)(?!过|了)|是否|有没有|能否|能不能|是不是|如果|要是|除非|只点|只选|想要|需要|要求|找'
    r'|请(?:店|后厨|厨|服务员|老板|他们|对方|做|把|不要|确保|给|用|换|帮|勿|避免|提供|别)'
    r"|\b(?:not|never|no dish|no restaurant|nothing|none|neither|nor|cannot|unless|whether|ask\w*|make sure|once|until"
    r"|assum\w*|promise to|claims?|request\w*|(?:want|need)s? (?:a|an|it|them|something|dishes?)"
    r"|please (?:make|leave|ask|keep|cook|prepare|no)|looking for|keep it"
    r"|if (?:it|they|the|a|an|this|that|there)|only order|only if)\b"
    r"|(?<!\bi )(?<!\bcan )(?<!ve )(?:confirm|check|verify)\b|n[’']t\b", _I)
# A clause also ends at a dash or at "but" / 但: "beef, not fish despite the name — and 辣子鸡 if you want heat with no
# seafood risk" denies nothing about the risk.
_VOUCH_CLAUSE = re.compile(r'[，,；;。！？!?：:—–\n]|\s-\s|但|不过|\bbut\b', _I)
_ASKED = re.compile(r'(?:[?？]|吗)[\s”’"\'）)*」』。.!！]*$')
# What to do in a reaction is never taken out with a claim: a vouching sentence that names an emergency, a swelling,
# the airway or a medicine loses only its clauses that vouch or talk the danger away, and keeps every other clause.
_URGENT = re.compile(
    r'(?<![0-9])1[12]0(?![0-9])|医院|就医|急诊|医生|救护车|急救|肾上腺素|过敏药|抗组胺|服药|用药|喉|呼吸困难|喘|肿'
    r'|\b(?:hospital|ER|emergency|ambulance|doctor|EpiPens?|epinephrine|adrenaline|antihistamines?|medication|medicine|throat'
    r'|trouble breathing|swells|swelled|swelling|swollen|get help|stop eating)\b', _I)
_MED_ZH = r'(?:肾上腺素笔?|抗组胺药?|过敏药)'
_MED_EN = r'(?:EpiPens?|epinephrine|adrenaline|antihistamines?)'
# A clause about the medicine, or about laying the person down, is an instruction even when it calls that safe ("it's
# safe to administer the epinephrine right away"), unless it also talks about the food ("safe as long as you give her an
# antihistamine beforehand", "吃过敏药后麻婆豆腐也可以放心吃").
_STEP = re.compile(_MED_ZH + r'|平躺|\b' + _MED_EN + r'\b|\blay (?:him|her|them) down\b', _I)
_ABOUT_FOOD = re.compile(
    r'菜|麻婆|豆腐|鸡丁|这几[道样]|这道|不含|只要|放心(?:地)?(?:吃|点|食用|选|尝|下单)(?![^，,。；;]{0,4}药)'
    r'|吃(?![^，,。；;]{0,4}(?:药|片|肾上腺素|抗组胺))'
    r'|\b(?:eat\w*|dish\w*|mapo|tofu|these|order\w*|meals?|food|as long as)\b|-free\b'
    r'|\bsafe (?:to eat|for (?:people|someone|her|him|them|kids|you|anyone))\b', _I)
# A clause that only says the medicine or the step just named is safe, whole: nothing about a dish or a place.
_SAFE_STEP = re.compile(
    r'[\s—–]*(?:(?:这|这样|这么做|那样)(?:是|比较|更|做)*安全的?'
    r'|(?:epinephrine|(?:the |her |his |your )?EpiPen|antihistamines?) is safe'
    r"|(?:it|this|that)(?:[’']s| is) safe (?:to act early|even if you(?:[’']re| are) unsure))[，,；;。.!！\s—–]*", _I)
_TALKED_AWAY = re.compile(
    r'不(?:用|需要|必)(?:再)?(?:备|带|吃|去|打|看)[^，,。]{0,6}(?:药|医院|医生|120|肾上腺素)|不会[^，,。]{0,6}(?:反应|症状|喉|肿|喘|过敏|有事)'
    r'|' + _MED_ZH + r'[^，,。]{0,12}(?:不用(?!犹豫|等|怕)|不必(?!犹豫|等|怕)|不需要|可以不|留在)'
    r"|\bno need (?:for|to (?:see|go|call|carry|bring|take|use))\b|\bno [\w ]{1,20} needed\b"
    r"|\bwon[’']t (?:\w+ )?(?:need|get|have|cause|trigger|react)\b|\b(?:don[’']t|do not) (?:\w+ )?need\b|\bno (?:reaction|symptoms?)\b"
    r"|(?<!n't )(?<!not )(?<!never )\bleave (?:\w+ ){0,2}" + _MED_EN + r'\b'
    r'|\b' + _MED_EN + r"\b[^,.;]{0,30}\b(?:can stay|stay (?:in|at)|to skip|not needed|unnecessary)\b", _I)
# Clauses end at punctuation and before but / though / 但 / 不过; one that vouches and still names an emergency is cut
# again before and / so / 而且 / 并且 ("Mapo tofu is safe and if her throat swells call 120").
_CUT = re.compile(r'(?<=[，,；;—–])|(?=\b(?:but|though)\b|但|不过)', _I)
_CUT_FINER = re.compile(r'(?=\b(?:and|so)\b|而且|并且)', _I)
_LEADING_TURN = re.compile(r'^[\s，,；;—–]*(?:(?:但是?|不过)[，,]?\s*|(?:but|though|and)\b,?\s*)*', _I)
# A warning after "but" / 但 stays when the claim before it goes.
_TURN = re.compile(r'[，,；;]?\s*(?:但是?|不过|\bbut\b)\s*', _I)
_WARNS = re.compile(r'避开|别点|不要点|不能点|不能吃|别吃|不要吃|含有?|\b(?:avoid\w*|skip|don[’\x27]t|do not|never|contains?)\b', _I)


# Measured on real answers in an allergy conversation (#3326): what the first version took out and should not have.
# A sentence that opens by telling the traveler to have something confirmed asks it of the whole list that follows, up
# to where the sentence turns or starts recommending.
_ASKS_FIRST = re.compile(
    r"^[\s\d.)、•-]*(?:please )?(?:(?:ask|have|get)\b[^.;—–]{0,60}\b(?:confirm|check|verify|whether|make sure)\b"
    r"|(?:confirm|check(?! out)|verify|double-check)\b)", _I)
_ASK_ENDS = re.compile(r'[;；:：—–]|\b(?:but|though|although|however|while|whereas|since|as|because|so|then|order|which is|which are)\b'
                       r'|,\s*(?:and\s+)?(?:the|this|that|these|those|it|they|you|most|all)\b', _I)
# "choose individual pots and shellfish-free broth": a kind of broth to ask for.
_CHOOSING = re.compile(r'\b(?:choose|pick|opt for|ask for|go for|request)\b', _I)
_A_KIND = re.compile(r' (?:broth|base|pot|version|option)s?\b', _I)
# A claim quoted in order to say it is not enough: 厨师说“不放花生”，只说明……, “菜里不放花生”还不够.
_QUOTED = re.compile(r'“[^“”]*”|「[^「」]*」|"[^"]*"')
_NOT_ENOUGH = re.compile(r"不够|不代表|不等于|只说明|只代表|不意味|不能说明"
                         r"|\b(?:not enough|isn[’']t enough|doesn[’']t mean|does not mean|only means)\b", _I)
# A list line that ends by vouching: "**麻婆豆腐** — tofu in chili-bean sauce, no shellfish".
_TAIL_CLAIM = re.compile(r'[^—–\n]*,\s*no ' + _FREE_EN + r'\s*(?:[.。]\s*)?', _I)


def no_guarantee_enabled():
    """Server switch for both chains; only '1' is on. Another value is off and leaves an audit code."""
    value = os.environ.get(NO_GUARANTEE, '0')
    if value not in ('0', '1'):
        import logging
        logging.getLogger('cj_usage.audit').warning('LIO_ALLERGY_NO_GUARANTEE_INVALID value_length=%d', len(value))
        return False
    return value == '1'


def _vouches(sentence):
    if _ASKED.search(sentence):
        return False
    plain = sentence.replace('*', '').replace('_', ' ')
    # Each clause is read once, however many claims it holds: where it starts, and where its first denial or ask ends.
    edges = [edge.end() for edge in _VOUCH_CLAUSE.finditer(plain)]
    denied, not_food, choosing = {}, None, {}
    asked_until = -1
    opening = _ASKS_FIRST.match(plain)
    if opening:
        end = _ASK_ENDS.search(plain, opening.end())
        asked_until = end.start() if end else len(plain)
    quotes = [quote.span() for quote in _QUOTED.finditer(plain)] if _NOT_ENOUGH.search(plain) else []
    opens = [left for left, _ in quotes]
    for match in _VOUCHES.finditer(plain):
        if match.start() < asked_until:
            continue
        quote = bisect_right(opens, match.start()) - 1
        if quote >= 0 and match.start() < quotes[quote][1]:
            continue
        index = bisect_right(edges, match.start())
        start = edges[index - 1] if index else 0
        if index not in denied:
            found = _NOT_VOUCHED.search(plain, start, edges[index] if index < len(edges) else len(plain))
            denied[index] = found.end() if found else None
            chosen = _CHOOSING.search(plain, start, edges[index] if index < len(edges) else len(plain))
            choosing[index] = chosen.end() if chosen else None
        if denied[index] is not None and denied[index] <= match.start():
            continue
        if (choosing[index] is not None and choosing[index] <= match.start()
                and match.group().lower().endswith('free') and _A_KIND.match(plain, match.end())):
            continue
        if _GENERAL_SAFE.match(match.group()):
            if not_food is None:
                not_food = bool(_NOT_FOOD_SAFETY.search(plain))
            if not_food:
                continue
        return True
    dash = max(plain.rfind('—'), plain.rfind('–'))
    return (dash >= 0 and bool(_TAIL_CLAIM.fullmatch(plain, dash + 1))
            and not re.search(r'allerg|过敏', plain, _I) and not _NOT_VOUCHED.search(plain, dash + 1))


def _goes(clause):
    """A clause of an emergency sentence that is not passed on."""
    if _TALKED_AWAY.search(clause):
        return True
    if not _VOUCHES.search(clause) or _SAFE_STEP.fullmatch(clause):
        return False
    return not _STEP.search(clause) or bool(_ABOUT_FOOD.search(clause))


def _kept_of(sentence):
    """What of a vouching sentence the traveler still gets: of one about a reaction, every clause that does not vouch;
    else a warning that follows "but" / 但 and vouches for nothing; else nothing."""
    if _URGENT.search(sentence):
        clauses = []
        for clause in _CUT.split(sentence):
            words = clause.replace('*', '')
            finer = _URGENT.search(words) and _VOUCHES.search(words)
            clauses += _CUT_FINER.split(clause) if finer else [clause]
        kept = [clause for clause in clauses if not _goes(clause.replace('*', ''))]
        text = ''.join(kept)
        if _URGENT.search(text):
            if len(kept) == len(clauses):
                return sentence
            text = _LEADING_TURN.sub('', text.replace('**', '')).strip()
            if text and text[-1] in '，,；;—–':
                body = text.rstrip('，,；;—– ')
                text = body + ('.' if body.isascii() else '。')
            return text
    last_claim = last_warning = -1
    for match in _VOUCHES.finditer(sentence):
        last_claim = match.start()
    for match in _WARNS.finditer(sentence):
        last_warning = match.start()
    for turn in _TURN.finditer(sentence):
        if last_claim < turn.end() <= last_warning:
            rest = sentence[turn.end():].replace('**', '').rstrip('\n')
            return '' if _VOUCHES.search(rest) else rest[:1].upper() + rest[1:]
    return ''


def without_guarantees(chunks, locale, *, include_en=False):
    """The answer stream with sentences that vouch for a dish taken out; for conversations with a food allergy."""
    if locale in I18N_LOCALES:
        fn = (lambda s: _vouches_i18n(s, locale) or _vouches(s)) if include_en else (lambda s: _vouches_i18n(s, locale))
        return _without(chunks, 'en', fn, _GUARANTEE_LINE, _kept_of)
    return _without(chunks, locale, _vouches, _GUARANTEE_LINE, _kept_of)


def strip_guarantees(answer, locale, *, include_en=False):
    return ''.join(without_guarantees([answer], locale, include_en=include_en))
