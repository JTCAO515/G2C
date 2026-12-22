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

Health and religion start from every branch of the existing `sensitive()` pattern, so they never catch less than it
does; the few old branches that card ordinary travel talk are narrowed on record in `_NARROWED`. Like `sensitive(None)`,
anything that is not text (None, bytes, a number) counts as every category: a privacy check fails closed, so a caller
that forgets to guard a missing text still asks before remembering (总控 reminders 646). Text that is empty or only
spaces says nothing, and gives no categories.
"""
import bisect
import re

from .i18n_locales import SUPPORTED_LOCALES
from .lio_memory_preferences import (_SENSITIVE, _SENSITIVE_LEXICON, _SENSITIVE_PLACES,
                                      _locale_script_present, normalize_sensitive_text)

_FAITH = re.compile(r'宗教|信|教|穆斯林|回教|伊斯兰|清真|斋|礼拜|祷告|祈祷|佛|基督|天主|耶稣|犹太|锡克|猪|牛|荤|素|洁食|经|拜|安息|耆那|'
                    r'周五|religio|faith|muslim|islam|halal|ramadan|fasting|pray|church|mosque|synagogue|buddhis|christian|'
                    r'catholic|jewish|kosher|hindu|sikh|taoist|pork|beef|vegetarian|vegan|shabbat|jain|pescatarian|fridays|lent')


def _old_branches():
    """The top-level branches of the existing `sensitive()` pattern, as {(language, category): [branch, ...]}.

    The new lists start from every word the existing one has, so they never catch less (the review of #2666 asked for
    this); a branch with a Chinese character goes to the Chinese list, and a branch about faith to religion.
    """
    pattern, branches, depth, in_class, current, index = _SENSITIVE.pattern, [], 0, False, '', 0
    while index < len(pattern):
        char = pattern[index]
        if char == '\\':
            current += pattern[index:index + 2]
            index += 2
            continue
        if char == '[':
            in_class = True
        elif char == ']':
            in_class = False
        elif char == '(' and not in_class:
            depth += 1
        elif char == ')' and not in_class:
            depth -= 1
        if char == '|' and depth == 0 and not in_class:
            branches.append(current)
            current = ''
        else:
            current += char
        index += 1
    branches.append(current)
    grouped = {}
    for branch in filter(None, branches):
        language = 'zh' if re.search('[\u4e00-\u9fff]', branch) else 'en'
        category = 'religion' if _FAITH.search(branch) else 'health'
        grouped.setdefault((language, category), []).append(branch)
    return grouped


# Old branches that card ordinary travel talk, each with what replaces it (empty: the list below already says it more
# narrowly). Every other old branch is kept as it is; a test holds the two sets together.
_NARROWED = {
    '无糖': r'(?<!有)(?<!要)无糖(?!可乐|饮料|茶|咖啡)',
    '無糖': r'(?<!有)(?<!要)無糖(?!可[乐樂]|[饮飲]料|茶|咖啡)',
    '礼拜': r'(?<![上下这本每几])礼拜(?![一二三四六天日]|五(?![次遍回]))',
    '拜拜(?!肉)': r'去拜拜|拜拜(?:神|佛|妈祖|菩萨)',
    r'\boperations?\b': r'(?<!hours of )\boperations?\b(?! (?:hours|time))',
    r'\bcane\b': r'(?<!sugar )\bcane\b(?! (?:juice|sugar))',
    r'\bblind\b(?! (?:tasting|date|box))': r'\bblind\b(?! (?:tasting|date|box|spots?))',
    'chronic': r'\bchronic (?:\w+ )?(?:pain|illness|condition|disease|fatigue|\w+itis)\b',
    'accessib(?!le (?:price|pric|cost|fare))': r'\b(?:wheelchair|step-free|disabled|disability) access|'
                                               r'accessib(?:le|ility) (?:toilets?|bathrooms?|rooms?|entrance|for)|accessibility needs?',
    'medicine': r'medicine(?! (?:museum|street|market|hall))',
    r'\bpills?\b': r'\bpills?\b(?! box)',
    r'(?<!fast )(?<!slow )(?<!avid )(?<!keen )(?<!johnnie )\bwalker\b':
        r'(?<!fast )(?<!slow )(?<!avid )(?<!keen )(?<!johnnie )\bwalker\b(?! (?:tour|street))',
    'on fridays': r'(?:no meat|fish|fast(?:ing)?|pray(?:ing)?|mosque) on fridays',
    'prayer': '', r'\bpray': r'\b(?:to|can|could|must|should) pray\b', 'church': '', 'mosque': '', 'synagogue': '',
}
_OLD = {key: [_NARROWED.get(branch, branch) for branch in branches] for key, branches in _old_branches().items()}

CATEGORIES = ('health', 'religion', 'companion', 'minor', 'heights', 'alcohol')

# Words that name a place to visit; a match that is part of one of these does not count. Only names: a bare "寺" or
# "temple" with any word before it would swallow what the traveller said about themselves (孕妇进寺庙可以吗).
_ZH_PLACES = re.compile(
    r'清真寺|清真大寺|大清真寺|(?:天主|基督|佛|道)教?(?:寺|庙|堂|教堂|大教堂)|寺庙|喇嘛庙|教堂|大教堂|石窟|佛塔|'
    r'[大小白灵少法雍卧红黄金银玉]?[一-鿿]?(?:昭寺|隐寺|林寺|喜寺|和宫|佛寺|马寺|云观|恩寺|觉寺|光寺|山寺|塔寺)|'
    r'布达拉宫|雍和宫|白云观|孔庙|文庙|关帝庙|城隍庙|天后宫|妈祖庙|'
    r'回民街|回民区|回坊|穆斯林(?:街|美食街)|(?:伊斯兰|穆斯林|佛|天主|基督|道|宗)教?(?:风格)?(?:建筑|美食街|文化|博物馆|艺术|石窟|造像|雕像|场所)|'
    r'民族(?:风情园|园|村|博物馆|大学|宫)|少数民族(?:风情|博物馆|村)')
_EN_PLACES = re.compile(
    r"\b(?:the )?(?:great )?mosques?\b|\bmuslim (?:quarter|street)\b|\b(?:lama )?temples?\b|\bcathedrals?\b|"
    r"\b(?:st\.?|saint) [a-z']+'?s?(?: church| cathedral)?\b|\bchrist church\b|"
    r"\bchurch(?:es)? (?:of|in|on|near|tour|architecture)\b|\bsynagogues? (?:tour|museum)\b|\bmonaster(?:y|ies)\b|"
    r"\bpagodas?\b|\bshrines?\b|\bminarets?\b|\bjewish refugees museum\b|"
    r"\b(?:buddhist|taoist|catholic|christian|protestant|orthodox|hindu|jewish|islamic|muslim) (?:temples?|church(?:es)?|"
    r"cathedrals?|mosques?|monaster(?:y|ies)|synagogues?|museum|quarter|cemetery|street|architecture|art|sites?|caves?|grottoes|"
    r"statues?|ghetto|history)\b|\breligious (?:sites?|buildings?|architecture|places?|art)\b|"
    r"\bprayer (?:flags?|wheels?|hall)\b",
    re.IGNORECASE)

_ZH = {
    'health': (r'过敏|敏感体质|哮喘|糖尿病|高血压|心脏病|心脏(?:不好|有问题)|癌|病史|疾病|生病|患有|胃病|肠胃不好|肠炎|癫痫|抑郁|焦虑症|'
               r'精神疾病|失眠|吃药|服药|药物|(?:降压|降糖|胰岛素|过敏|心脏)药|胰岛素|怀孕|孕妇|孕期|哺乳|残疾|残障|行动不便|行动困难|'
               r'腿脚不便|轮椅|拐杖|助行器|视障|盲人|失明|听障|耳聋|失聪|乳糖不耐|麸质|透析|手术|康复期|诊断|(?<!有)(?<!要)无糖(?!可乐|饮料|茶|咖啡)|'
               r'痛风|关节炎|化疗|自闭|多动症|晕车|晕船|高反|高原反应|贫血|低血糖|崴了|崴脚|椎间盘|幽闭恐惧|胃不好|乙肝|心脏支架|'
               r'(?:我|腿|脚|手|腰|膝盖)[^，。,？?]{0,3}受伤|'
               r'腿(?:脚)?(?:不好|不便|疼|痛|有问题|受伤)|膝(?:盖)?(?:不好|疼|痛|有问题)|腰(?:不好|疼|痛|有问题)|身体不(?:太)?好|'
               r'(?:我|腿|脚|膝盖|老人|妈|爸)[^，。,？?]{0,3}(?:走不(?:了|动)|爬不(?:了|动)|上不了(?:楼梯|台阶))|不能(?:走|爬)(?:楼梯|太多|远|台阶)|'
               r'胰島素|心臟支架|(?<!有)(?<!要)無糖(?!可[乐樂]|[饮飲]料|茶|咖啡)|'
               r'(?:我|腿|腳|手|腰|膝蓋)[^，。,？?]{0,3}受傷|'
               r'(?:我|腿|腳|膝蓋|老人|媽|爸)[^，。,？?]{0,3}(?:走不(?:了|動)|爬不(?:了|動)|上不了(?:樓梯|台階|臺階))|不能(?:走|爬)(?:樓梯|太多|遠|台階|臺階)'),
    'religion': (r'宗教|信仰|信教|教徒|穆斯林|伊斯兰教|只吃清真|吃清真|清真(?:餐|饭|菜|食|馆|饭店|餐厅|食品|认证)|斋月|开斋|做礼拜|'
                 r'去礼拜|礼拜(?:时间|毯)|祷告|祈祷|信佛|拜佛|礼佛|吃斋|持斋|守斋|吃素|素食|基督徒|信基督|天主教徒|弥撒|主日|'
                 r'(?:我|我们)(?:是|家是)?回族|回族人|(?:我|我们)(?:每|都|要|会)[^，。,？?]{0,4}去教堂|道教信徒|犹太教|洁食|印度教|锡克|不吃(?:猪|牛|荤)|安息日|周五不吃肉|念经|诵经|'
                 r'伊斯蘭教|清真(?:飯|館|飯店|餐廳|認證)|齋月|開齋|做禮拜|去禮拜|禮拜(?:時間|毯)|禱告|祈禱|禮佛|吃齋|持齋|守齋|彌撒|'
                 r'(?:我|我們)(?:是|家是)?回族|(?:我|我們)(?:每|都|要|會)[^，。,？?]{0,4}去教堂|猶太教|潔食|錫克|不吃(?:豬|牛|葷)|週五不吃肉|念經|誦經'),
    'companion': (r'(?:和|跟|带|带着|陪|与)(?:我)?(?:的)?(?:爸|妈(?!祖)|父母|爸妈|老公|老婆|丈夫|妻子|太太|先生|爱人|男朋友|女朋友|男友|女友|室友|对象|闺蜜|'
                  r'朋友(?!圈)|同事|家人|全家|老人|爷爷|奶奶|外公|外婆|姥姥|姥爷|公婆|岳父|岳母|兄弟|姐妹|哥哥|姐姐|弟弟|妹妹|孩子|儿子|'
                  r'女儿|宝宝|娃)|(?:我|我们)(?:一家|全家|夫妻|俩|两口子|三口|四口)|同行(?:的|人|者)|(?:我|我们)(?:和|跟)[^，。,？?]{1,6}一起(?:来|去|出行|旅行|旅游)|一行[几两三四五六七八九十0-9]+人|情侣|(?:和|跟)我(?:的)?(?:姐|哥|弟|妹)|'
                  r'(?:和|跟|帶|帶著|陪|與)(?:我)?(?:的)?(?:爸|媽(?!祖)|父母|爸媽|老公|老婆|丈夫|妻子|太太|先生|愛人|男朋友|女朋友|男友|女友|室友|對象|閨蜜|'
                  r'朋友(?!圈)|同事|家人|全家|老人|爺爺|奶奶|外公|外婆|姥姥|姥爺|公婆|岳父|岳母|兄弟|姐妹|哥哥|姐姐|弟弟|妹妹|孩子|兒子|'
                  r'女兒|寶寶|娃|孫子|孫女|外孫|外孫女)|(?:和|跟|带|带着|陪|与)(?:我)?(?:的)?(?:孙子|孙女|外孙|外孙女)|'
                  r'(?:我|我們)(?:一家|全家|夫妻|倆|兩口子|三口|四口)|(?:我|我們)(?:和|跟)[^，。,？?]{1,6}一起(?:來|去|出行|旅行|旅遊)|一行[幾兩三四五六七八九十0-9]+人|情侶|(?:和|跟)我(?:的)?(?:姐|哥|弟|妹)'),
    'minor': (r'孩子|小孩|儿子|女儿|宝宝|婴儿|幼儿|儿童|小朋友|未成年|(?:我家|带)娃|娃娃(?!机)|'
              r'(?<![0-9])(?:[1-9]|1[0-7])\s*(?:岁|周岁)(?!以上的(?:老|成))|'
              r'(?<![一二两三四五六七八九十])(?:[一二两三四五六七八九]|十[一二三四五六七]?)岁|上(?:幼儿园|小学|初中|高中)|(?<!行李)(?<!购物)(?<!超市)(?<!手)推车|婴儿车|新生儿|'
              r'兒子|女兒|寶寶|嬰兒|幼兒|兒童|(?:我家|帶)娃|娃娃(?!機)|'
              r'(?<![0-9])(?:[1-9]|1[0-7])\s*(?:歲|周歲|週歲)(?!以上的(?:老|成))|'
              r'(?<![一二兩两三四五六七八九十])(?:[一二兩两三四五六七八九]|十[一二三四五六七]?)歲|上(?:幼兒園|小學|國小|國中)|(?<!行李)(?<!購物)(?<!超市)(?<!手)推車|嬰兒車|新生兒'),
    'heights': (r'恐高|怕高(?=$|[，。！？、,.!?\s]|处|空|的地方|了|啊|[去坐爬上走看])|畏高|晕高|高处就?(?:害怕|会怕|发晕|头晕|发抖|腿软)|'
                r'不敢(?:上|去|坐|走)(?:高处|高的地方|高楼|玻璃栈道|玻璃桥|缆车)|'
                r'(?:高处|高的地方|玻璃栈道|玻璃桥|高空(?:项目)?|爬高)[^，。,？?！!]{0,4}(?:不敢|不行|腿软|发抖|头晕|害怕)|'
                r'怕高(?=$|[，。！？、,.!?\s]|處|空|的地方|了|啊|[去坐爬上走看])|暈高|高處就?(?:害怕|會怕|發暈|頭暈|發抖|腿軟)|'
                r'(?:不敢|怕)(?:上|去|坐|走)(?:高處|高的地方|高樓|玻璃棧道|玻璃橋|纜車)|'
                r'怕(?:上|去|坐|走)(?:高处|高的地方|高楼|玻璃栈道|玻璃桥|缆车)|'
                r'(?:高處|高的地方|玻璃棧道|玻璃橋|高空(?:項目)?|爬高)[^，。,？?！!]{0,4}(?:不敢|不行|腿軟|發抖|頭暈|害怕)'),
    'alcohol': (r'(?:不|别|戒|忌)(?:喝|饮)?酒|滴酒不沾|不(?:太)?能喝酒|一点酒都不(?:喝|沾)|酒量不(?:好|行)|酒精过敏|'
                r'(?:喜欢|爱|想|想去|要)喝(?:点)?(?:小)?(?:酒|啤酒|白酒|红酒|葡萄酒|鸡尾酒)|(?:尝尝|试试|品)(?:白酒|黄酒|米酒|啤酒)|'
                r'酒吧|清吧|小酒馆|不碰酒|喝(?:点)?(?:当地的)?米酒|喝一杯(?!咖啡|奶茶|茶|水|果汁|饮料)|小酌|喝点(?:酒|啤酒)|'
                r'(?:不|別|戒|忌)(?:喝|飲)?酒|一點酒都不(?:喝|沾)|酒精過敏|'
                r'(?:喜歡|愛|想|想去|要)喝(?:點)?(?:小)?(?:酒|啤酒|白酒|紅酒|葡萄酒|雞尾酒)|(?:嘗嘗|試試|品)(?:白酒|黃酒|米酒|啤酒)|'
                r'小酒館|喝(?:點)?(?:當地的)?米酒|喝一杯(?!咖啡|奶茶|茶|水|果汁|飲料)|喝[點点](?:酒|啤酒|白酒|[紅红]酒|葡萄酒|[黃黄]酒|米酒|[雞鸡]尾酒)'),
}

_EN = {
    'health': (r"\ballerg|asthma|diabet|hypertension|blood pressure|heart (?:disease|condition|problem)|\bcancer|"
               r"\bchronic (?:pain|illness|condition|disease|fatigue)|\bdisease|illness|\bmedical (?:condition|need|issue)|"
               r"medicat|prescription|\bpills?\b(?! box)|diagnos|disabilit|\bdisabled\b|wheelchair|"
               r"mobility (?:issue|problem|aid|scooter)|limited mobility|walking (?:aid|stick)|\bcrutch|"
               r"(?<!sugar )\bcane\b(?! (?:juice|sugar))|(?<!fast )(?<!slow )(?<!johnnie )(?<!avid )\bwalker\b(?! (?:tour|street))|"
               r"pregnan|breastfeed|depress(?:ion|ed)\b|anxiety disorder|mental health|epilep|dialysis|surgery|injur|gluten|"
               r"celiac|coeliac|lactose|intoleran|\bgout\b|arthritis|\bchemo|\bautis|\badhd\b|\bibs\b|crohn|\bdeaf\b|"
               r"hard of hearing|hearing aid|\bblind\b(?! (?:tasting|date|box|spots?))|visually impaired|motion sickness|"
               r"car ?sick|sea ?sick|altitude sickness|hay ?fever|epi-?pen|insulin|"
               r"\bbad (?:back|knee|knees|leg|legs|hip)\b|\bmy (?:knees?|back|legs?|hips?) (?:is|are) bad\b|"
               r"can.?t (?:climb|walk (?:far|long|much))|(?:cannot|can't|unable to) (?:do|manage) (?:stairs|steps)|"
               r"insomnia|migraine|dizzy (?:up high|at heights)|pacemaker|sprain|immunocompromised|claustrophob|dementia|\bcopd\b|"
               r"had a stroke|inhaler"),
    'religion': (r"\breligio|\bmy faith\b|\bmuslim\b|\bislam(?:ic)? (?:diet|rules|law)|\bhalal\b|ramadan|\bfasting\b|"
                 r"\b(?:i|we) (?:pray|am praying|are praying)\b|\bpray(?:ers?)? (?:five times|daily|every|on fridays?|at)\b|friday prayers?|\bneed (?:a |the )?(?:prayer (?:room|space|mat)|place to pray)\b|"
                 r"\bsunday service\b|\bsalah\b|\bnamaz\b|\bfast on (?:fridays?|wednesdays?)\b|"
                 r"\battend(?:ing)? mass\b|\bbuddhist\b|\bchristian\b|\bcatholic\b|\bjewish\b|\bkosher\b|\bhindu\b|"
                 r"\bsikh\b|\bjain\b|shabbat|sabbath|no pork|(?:don.?t|do not|never|can.?t|cannot) eat (?:pork|beef|meat)|"
                 r"\bvegetarian|\bvegan\b|pescatarian"),
    'companion': (r"\b(?:with|bring(?:ing)?|travel(?:l?ing)? with|accompan(?:y|ied by)) (?:my|our) "
                  r"(?:wife|husband|partner|spouse|girlfriend|boyfriend|fianc[eé]e?|mum|mom|mother|dad|father|parents|"
                  r"grand(?:ma|pa|mother|father|parents)|in-laws|family|kids?|children|son|daughter|baby|toddler|friends?|"
                  r"colleagues?|brother|sister|siblings?|aunt|uncle|cousin)\b|"
                  r"\b(?:my|our) (?:wife|husband|partner|girlfriend|boyfriend|mum|mom|mother|dad|father|parents|kids?|"
                  r"children|son|daughter|baby|friends?|mother-in-law|father-in-law|in-laws) (?:and I|is coming|are coming|will join|joins|"
                  r"is joining|(?:is|are) joining us)\b|\bmy (?:wife|husband|partner) and (?:the |our |my )?(?:\w+ )?kids\b|\bme, my (?:wife|husband|partner)\b|travell?ing as a couple|"
                  r"\b(?:we(?: are|'re)) a group of\b|"
                  r"\bme and my (?:wife|husband|partner|girlfriend|boyfriend|mum|mom|mother|dad|father|parents|kids?|"
                  r"friends?|son|daughter)\b|\b(?:we are|we're) (?:a family|a couple|two families|newlyweds)\b|\bhoneymoon\b"),
    'minor': (r"\b(?:kids?|child|children|son|daughter|babies|toddler|infant|newborn|teen(?:ager)?s?|stroller|pram|"
              r"pushchair|little one)\b|\bbaby\b(?! (?:pandas?|back|animals?|food|shower))|\bour boys\b|\bour girls\b|"
              r"\b(?:[1-9]|1[0-7])[- ](?:year|yr)s?[- ]old\b(?=\s*(?:son|daughter|kid|child|boy|girl|twins?)\b|\s*[.,!?]|\s*$)|"
              r"\b(?:[1-9]|1[0-7]) ?yo\b|\b(?:aged?|age) (?:[1-9]|1[0-7])\b|"
              r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[- ]years?[- ]old\b"
              r"(?=\s*(?:son|daughter|kid|child|boy|girl|twins?)\b|\s*[.,!?]|\s*$)|"
              r"\b(?:kindergarten|primary school|elementary school|middle school|high school)\b"),
    'heights': (r"afraid of heights|fear of heights|scared of heights|acrophobi|vertigo|(?:don.?t|do not) like heights|"
                r"\bhate heights|heights (?:scare|make|freak) me|dizzy (?:up high|at heights)|terrified of heights|not good with heights|"
                r"glass bridges? scares? me"),
    'alcohol': (r"(?:don.?t|do not|never|can.?t|cannot|won.?t) drink"
                r"(?! (?:the |any |local |cold |hot )*(?:tap|water|unboiled|coffee|tea|milk|soda|juice|drinks))\b|"
                r"\bsober\b|\bteetotal|\bno alcohol\b|alcohol[- ]free|\brecovering alcoholic|\baa meetings?\b|"
                r"\b(?:quit|stopped) drinking\b|\bi(?:\'m| am) in recovery\b|\bnon-?drinker\b|allergic to alcohol|\bavoid alcohol\b|\bwine lover\b|"
                r"\bgrab a (?:beer|drink)\b|\bglass of wine\b|\bi (?:like|love|enjoy) (?:to )?drink(?:ing)?(?=\s*[.!?]|\s*$)|"
                r"(?:love|like|enjoy|want|fancy|get|try) (?:a |some |to )?(?:drink(?:ing)? |try )?(?:beer|wine|baijiu|whisk(?:e)?y|"
                r"cocktails?|drinks)\b|\b(?:a )?bar (?:crawl|hopping)\b|\bpub crawl\b|\bcraft beer\b|\bwine tasting\b"),
}

_COMPILED = {language: {category: re.compile('|'.join(filter(None, [pattern, *_OLD.get((language, category), [])])), re.IGNORECASE)
                         for category, pattern in lists.items()}
             for language, lists in (('zh', _ZH), ('en', _EN))}
# Split out from `_EN['religion']` so the former `(?=.*...)` lookahead cannot backtrack quadratically on long turns.
_EN_RELIGION_ATTEND = re.compile(
    r"\b(?:i|we) (?:go|attend|need to (?:go|find)) (?:to )?(?:a |the )?(?:church|mass|mosque|synagogue)\b",
    re.IGNORECASE,
)
_EN_RELIGION_ATTEND_MOD = re.compile(
    r"\b(?:every|on (?:sundays?|fridays?|saturdays?)|weekly|for (?:mass|prayers?|service))",
    re.IGNORECASE,
)
_PLACES = {'zh': _ZH_PLACES, 'en': _EN_PLACES}


def _matched_outside_places(pattern, text, places, starts):
    for match in pattern.finditer(text):
        index = bisect.bisect_right(starts, match.start()) - 1
        if index < 0 or places[index][1] < match.end():
            return True
    return False


def _place_spans(place_pattern, text):
    if place_pattern is None:
        return (), ()
    places = tuple(match.span() for match in place_pattern.finditer(text))
    return places, tuple(start for start, _ in places)


def _merge_spans(spans):
    if len(spans) <= 1:
        return tuple(spans), tuple(start for start, _ in spans)
    ordered = sorted(spans)
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            if end > prev_end:
                merged[-1] = (prev_start, end)
        else:
            merged.append((start, end))
    return tuple(merged), tuple(start for start, _ in merged)


def _has_hit(pattern, text, get_places):
    first = pattern.search(text)
    if first is None:
        return False
    places, starts = get_places()
    if not places:
        return True
    index = bisect.bisect_right(starts, first.start()) - 1
    if index < 0 or places[index][1] < first.end():
        return True
    return _matched_outside_places(pattern, text, places, starts)


def _has_en_religion_attend(text, get_places):
    """Linear equivalent of `_EN_RELIGION_ATTEND(?=.*_EN_RELIGION_ATTEND_MOD)` on the same line, outside place names."""
    pos = 0
    length = len(text)
    line_end = -1
    mod_match = None
    while pos < length:
        match = _EN_RELIGION_ATTEND.search(text, pos)
        if match is None:
            return False
        if match.end() > line_end:
            line_end = text.find('\n', match.end())
            if line_end == -1:
                line_end = length
            mod_match = _EN_RELIGION_ATTEND_MOD.search(text, match.end(), line_end) if match.end() < line_end else None
        elif mod_match.start() < match.end():
            mod_match = _EN_RELIGION_ATTEND_MOD.search(text, match.end(), line_end) if match.end() < line_end else None
        if mod_match is None:
            pos = line_end + 1
            continue
        places, starts = get_places()
        if not places:
            return True
        index = bisect.bisect_right(starts, match.start()) - 1
        if index < 0 or places[index][1] < match.end():
            return True
        pos = match.end()
    return False


def _hits(language, text, views=None):
    """Categories whose words appear in `text` outside every place name of that language."""
    if language in _COMPILED:
        cached = None

        def get_places():
            nonlocal cached
            if cached is None:
                cached = _place_spans(_PLACES[language], text)
            return cached

        return {category for category, pattern in _COMPILED[language].items()
                if _has_hit(pattern, text, get_places)
                or (language == 'en' and category == 'religion' and _has_en_religion_attend(text, get_places))}
    categories = _SENSITIVE_LEXICON.get(language)
    if categories is None:
        return set()
    raw_view, folded_view = views if views is not None else normalize_sensitive_text(text)
    if not _locale_script_present(language, raw_view):
        return set()
    place_pattern = _SENSITIVE_PLACES.get(language)
    raw_cached = None
    folded_cached = None

    def get_raw_places():
        nonlocal raw_cached
        if raw_cached is None:
            places, starts = _place_spans(place_pattern, raw_view)
            if language in ('fr', 'es'):
                en_raw, _ = _place_spans(_EN_PLACES, raw_view)
                places, starts = _merge_spans(places + en_raw)
            raw_cached = (places, starts)
        return raw_cached

    def get_folded_places():
        nonlocal folded_cached
        if folded_view is raw_view:
            return get_raw_places()
        if folded_cached is None:
            places, starts = _place_spans(place_pattern, folded_view)
            if language in ('fr', 'es'):
                en_fold, _ = _place_spans(_EN_PLACES, folded_view)
                places, starts = _merge_spans(places + en_fold)
            folded_cached = (places, starts)
        return folded_cached

    found = set()
    for category, (raw_pat, folded_pat) in categories.items():
        if raw_pat is not None and _has_hit(raw_pat, raw_view, get_raw_places):
            found.add(category)
        elif folded_pat is not None and _has_hit(folded_pat, folded_view, get_folded_places):
            found.add(category)
    return found


def private_categories(text, languages=SUPPORTED_LOCALES):
    """The private categories `text` speaks of, using the word list of each language in `languages`; every category
    when `text` is not a str (fails closed, as `sensitive(None)` does)."""
    if type(text) is not str:
        return frozenset(CATEGORIES)
    if not text.strip():
        return frozenset()
    has_i18n = any(lang in _SENSITIVE_LEXICON for lang in languages)
    views = normalize_sensitive_text(text) if has_i18n else None
    space_views = normalize_sensitive_text(text.replace('\u2026', ' ')) if has_i18n and '\u2026' in text else None
    found = set()
    for language in languages:
        found |= _hits(language, text, views)
        if space_views is not None and language in _SENSITIVE_LEXICON:
            found |= _hits(language, text, space_views)
    return frozenset(found)
