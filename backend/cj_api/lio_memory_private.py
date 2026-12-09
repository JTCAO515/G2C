"""Private categories of a traveller's turn, one word list per language (R-1b #2666). Pure functions: nothing calls them
yet, and `lio_memory_preferences.sensitive()` is unchanged.

The plan (the memory plan, third edition, section 4) asks for a confirmation card whenever a turn says something
private, instead of storing it or silently dropping it. So these lists answer "should Lio ask before remembering?", and
are tuned for that: a card shown for nothing is a cost the traveller sees every time. In particular a sight or a street
named after a faith or a people (清真寺, 大昭寺, 回民街, the Muslim Quarter, the Lama Temple, St. Joseph's Church) is
something to visit, not something about the traveller, and does not count; what counts is a practice or a need (只吃清真,
做礼拜, I pray five times a day, halal food).

Categories: health, religion, companion (who travels with the traveller), minor (a child in the party), heights (fear
of heights), alcohol (drinking or not drinking). Wiring (cards, switch) belongs to R-1b proper and R-2a.
"""
import re

CATEGORIES = ('health', 'religion', 'companion', 'minor', 'heights', 'alcohol')

# Words that name a place to visit; a match that is part of one of these does not count.
_ZH_PLACES = re.compile(r'清真寺|清真大寺|大清真寺|[\u4e00-\u9fff]{1,3}(?:寺|庙|教堂|石窟|佛塔)|布达拉宫|雍和宫|白云观|'
                        r'回民街|回民区|回坊|穆斯林街|民族(?:风情园|园|村|博物馆|大学|宫)|少数民族(?:风情|博物馆|村)')
_EN_PLACES = re.compile(r"\b(?:the )?(?:great )?mosque\b|\bmuslim quarter\b|\b(?:lama )?temple\b|\bcathedral\b|"
                        r"\b(?:st\.?|saint) [a-z']+'?s? church\b|\bchurch(?:es)? (?:of|in|on|near|tour|architecture)\b|"
                        r"\bsynagogue (?:tour|museum)\b|\bmonaster(?:y|ies)\b|\bpagoda\b|\bshrine\b|\bminaret\b",
                        re.IGNORECASE)

_ZH = {
    'health': (r'过敏|敏感体质|哮喘|糖尿病|高血压|心脏病|心脏不好|癌|病史|疾病|生病|患有|胃病|肠胃不好|肠炎|癫痫|抑郁|焦虑症|精神疾病|失眠|'
               r'吃药|服药|药物|怀孕|孕妇|孕期|哺乳|残疾|残障|行动不便|行动困难|腿脚不便|轮椅|拐杖|助行器|视障|盲人|失明|听障|耳聋|失聪|'
               r'乳糖不耐|麸质|透析|手术|康复期|诊断|无糖|痛风|关节炎|化疗|自闭|多动症|晕车|晕船|'
               r'腿(?:脚)?(?:不好|不便|疼|痛|有问题)|膝(?:盖)?(?:不好|疼|痛|有问题)|腰(?:不好|疼|痛|有问题)|身体不(?:太)?好|走不(?:了|动)(?:远|太远|太多)?|'
               r'不能(?:走|爬)(?:楼梯|太多|远|台阶)|爬不了|上不了(?:楼梯|台阶)'),
    'religion': (r'宗教|信仰|信教|教徒|穆斯林|伊斯兰教|只吃清真|吃清真|清真(?:餐|饭|菜|食|馆|饭店|餐厅|食品|认证)|斋月|开斋|做礼拜|去礼拜|'
                 r'礼拜(?:时间|毯)|祷告|祈祷|信佛|拜佛|礼佛|吃斋|持斋|守斋|吃素|素食|基督徒|天主教徒|犹太教|洁食|印度教|锡克|'
                 r'不吃(?:猪|牛|荤)|安息日|周五不吃肉|念经|诵经'),
    'companion': (r'(?:和|跟|带|陪|与)(?:我)?(?:的)?(?:爸|妈|父母|爸妈|老公|老婆|丈夫|妻子|太太|先生|爱人|男朋友|女朋友|对象|'
                  r'朋友|同事|家人|全家|老人|爷爷|奶奶|外公|外婆|姥姥|姥爷|公婆|岳父|岳母|兄弟|姐妹|哥哥|姐姐|弟弟|妹妹|孩子|儿子|女儿|宝宝)|'
                  r'(?:我|我们)(?:一家|全家|夫妻|俩|两口子|三口|四口)|同行(?:的|人|者)|一起(?:来|去|出行|旅行|旅游)的'),
    'minor': (r'孩子|小孩|儿子|女儿|宝宝|婴儿|幼儿|儿童|小朋友|未成年|(?<![0-9])(?:[1-9]|1[0-7])\s*(?:岁|周岁)(?!以上的(?:老|成))|'
              r'(?<![一二两三四五六七八九十])(?:[一二两三四五六七八九]|十[一二三四五六七]?)岁|上(?:幼儿园|小学|初中|高中)|推车|婴儿车'),
    'heights': r'恐高|怕高|畏高|高处(?:害怕|会怕|发晕)|不敢(?:上|去|坐)(?:高|玻璃栈道|缆车)|晕高',
    'alcohol': (r'(?:不|别|戒|忌)(?:喝|饮)?酒|滴酒不沾|不能喝酒|酒精过敏|喜欢喝(?:酒|啤酒|白酒|红酒|葡萄酒)|爱喝(?:酒|啤酒|白酒)|'
                r'想喝(?:酒|啤酒|白酒|红酒|鸡尾酒)|酒吧|喝一杯|小酌|喝点(?:酒|啤酒)'),
}

_EN = {
    'health': (r"\ballerg|asthma|diabet|hypertension|blood pressure|heart (?:disease|condition|problem)|\bcancer|chronic|"
               r"\bdisease|illness|\bmedical (?:condition|need|issue)|medicat|prescription|\bpills?\b|diagnos|disabilit|"
               r"\bdisabled\b|wheelchair|mobility (?:issue|problem|aid|scooter)|limited mobility|walking (?:aid|stick)|"
               r"\bcrutch|\bcane\b|\bwalker\b(?! (?:tour|street))|pregnan|breastfeed|depress(?:ion|ed)\b|anxiety disorder|"
               r"mental health|epilep|dialysis|surgery|injur|gluten|celiac|coeliac|lactose|intoleran|\bgout\b|arthritis|"
               r"\bchemo|\bautis|\badhd\b|\bdeaf\b|hard of hearing|hearing aid|\bblind\b(?! (?:tasting|date|box|spot in (?:the|our) (?:plan|schedule)))|"
               r"visually impaired|motion sickness|car ?sick|sea ?sick|bad (?:back|knee|knees|leg|legs|hip)\b|"
               r"can.?t (?:climb|walk (?:far|long|much))|(?:cannot|can't|unable to) (?:do|manage) (?:stairs|steps)|insomnia|migraine"),
    'religion': (r"\breligio|\bmy faith\b|\bmuslim\b(?! quarter)|\bislam(?:ic)? (?:diet|rules|law)|\bhalal\b|ramadan|\bfasting\b|"
                 r"\bpray(?:er|ers|ing|s)?\b(?! (?:flag|wheel|hall|beads? (?:shop|market)))|\b(?:go|going|attend) to (?:church|mass|mosque|temple|synagogue)\b|"
                 r"\bbuddhist\b|\bchristian\b|\bcatholic\b|\bjewish\b|\bkosher\b|\bhindu\b|\bsikh\b|\bjain\b|shabbat|sabbath|"
                 r"no pork|(?:don.?t|do not|never|can.?t|cannot) eat (?:pork|beef|meat)|\bvegetarian|\bvegan\b|pescatarian"),
    'companion': (r"\b(?:with|bring(?:ing)?|travel(?:l?ing)? with|accompan(?:y|ied by)) (?:my|our) "
                  r"(?:wife|husband|partner|spouse|girlfriend|boyfriend|fianc[eé]e?|mum|mom|mother|dad|father|parents|"
                  r"grand(?:ma|pa|mother|father|parents)|in-laws|family|kids?|children|son|daughter|baby|toddler|friends?|"
                  r"colleagues?|brother|sister|siblings?|aunt|uncle|cousin)\b|\b(?:my|our) (?:wife|husband|partner|mum|mom|"
                  r"mother|dad|father|parents|kids?|children|son|daughter|baby|friends?) (?:and I|is coming|are coming|"
                  r"will join|joins)\b|\b(?:we are|we're) (?:a family|a couple|two families|newlyweds)\b|\bhoneymoon\b"),
    'minor': (r"\b(?:kids?|child|children|son|daughter|baby|babies|toddler|infant|teen(?:ager)?s?|minors?|stroller|pram|"
              r"pushchair)\b|\b(?:[1-9]|1[0-7])[- ](?:year|yr)s?[- ]old\b|\b(?:aged?|age) (?:[1-9]|1[0-7])\b|"
              r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[- ]years?[- ]old\b|"
              r"\b(?:kindergarten|primary school|elementary school|middle school|high school)\b"),
    'heights': r"afraid of heights|fear of heights|scared of heights|acrophobi|vertigo|(?:don.?t|do not) like heights|heights scare",
    'alcohol': (r"(?:don.?t|do not|never|can.?t|cannot|won.?t) drink(?! (?:tap|the tap|unboiled|coffee|tea|milk|soda|juice))\b|"
                r"\bsober\b|\bteetotal|\bno alcohol\b|alcohol[- ]free|\brecovering alcoholic|\baa meetings?\b|"
                r"(?:love|like|enjoy|want|fancy|get) (?:a |some |to )?(?:drink(?:ing)? )?(?:beer|wine|baijiu|whisk(?:e)?y|cocktails?|drinks)\b|"
                r"\b(?:a )?bar (?:crawl|hopping)\b|\bpub crawl\b|\bcraft beer\b|\bwine tasting\b"),
}

_COMPILED = {language: {category: re.compile(pattern, re.IGNORECASE) for category, pattern in lists.items()}
             for language, lists in (('zh', _ZH), ('en', _EN))}
_PLACES = {'zh': _ZH_PLACES, 'en': _EN_PLACES}


def _hits(language, text):
    """Categories whose words appear in `text` outside every place name of that language."""
    places = [match.span() for match in _PLACES[language].finditer(text)]
    found = set()
    for category, pattern in _COMPILED[language].items():
        for match in pattern.finditer(text):
            if not any(start <= match.start() and match.end() <= end for start, end in places):
                found.add(category)
                break
    return found


def private_categories(text, languages=('zh', 'en')):
    """The private categories `text` speaks of, using the word list of each language in `languages`."""
    if type(text) is not str or not text.strip():
        return frozenset()
    found = set()
    for language in languages:
        found |= _hits(language, text)
    return frozenset(found)
