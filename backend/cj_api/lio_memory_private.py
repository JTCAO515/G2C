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
try:
    import re._constants as _re_constants
    import re._parser as _re_parser
except ImportError:  # pragma: no cover - Python < 3.11 fallback
    import sre_constants as _re_constants
    import sre_parse as _re_parser

from .i18n_locales import SUPPORTED_LOCALES
from .lio_memory_preferences import (_SENSITIVE, _SENSITIVE_LEXICON, _SENSITIVE_PLACES,
                                      normalize_sensitive_text)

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

_POSSESSIVE_REPEAT = getattr(_re_constants, 'POSSESSIVE_REPEAT', None)
_REPEAT_OPS = tuple(op for op in (_re_constants.MAX_REPEAT, _re_constants.MIN_REPEAT, _POSSESSIVE_REPEAT)
                    if op is not None)
_ATTEND_LITS = ('church', 'mass', 'mosque', 'synagogue')
_ATTEND_ITEMS = tuple((lit, frozenset(lit)) for lit in _ATTEND_LITS)

# Script tags matching `lio_memory_preferences._locale_script_present` plus CJK (for `zh`) and emoji (for `en`).
_SCRIPT_CJK = 1
_SCRIPT_JA = 2
_SCRIPT_KO = 4
_SCRIPT_RU = 8
_SCRIPT_EMOJI = 16
_SCRIPT_LATIN = 32
_SCRIPT_EDGE = 64


def _char_script_mask(ch):
    code = ord(ch)
    if (0x0041 <= code <= 0x005a) or (0x0061 <= code <= 0x007a):
        return _SCRIPT_LATIN
    if code < 0x00c0:
        return 0
    if code <= 0x024f or 0x1e00 <= code <= 0x1eff or ch in ('œ', 'æ'):
        return _SCRIPT_LATIN | (_SCRIPT_EDGE if code == 0x0131 else 0)
    if code == 0x0307:
        return _SCRIPT_EDGE
    if 0x0400 <= code <= 0x04ff:
        return _SCRIPT_RU
    if 0x3400 <= code <= 0x9fff:
        return _SCRIPT_CJK | _SCRIPT_JA
    if 0x3040 <= code <= 0x30ff:
        return _SCRIPT_JA
    if 0xac00 <= code <= 0xd7af or 0x1100 <= code <= 0x11ff or 0x3130 <= code <= 0x318f:
        return _SCRIPT_KO
    if 0x2600 <= code <= 0x27bf or 0x1f000 <= code <= 0x1ffff:
        return _SCRIPT_EMOJI
    return 0


def _script_mask(chars, is_ascii):
    if is_ascii:
        for ch in chars:
            if ch.isalpha():
                return _SCRIPT_LATIN
        return 0
    mask = 0
    for ch in chars:
        mask |= _char_script_mask(ch)
    return mask


def _split_top_level(pattern):
    branches, depth, in_class, class_start, current, index = [], 0, False, False, '', 0
    length = len(pattern)
    while index < length:
        char = pattern[index]
        if char == '\\':
            current += pattern[index:index + 2]
            index += 2
            continue
        if in_class:
            if char == '^' and class_start:
                pass
            elif char == ']' and not class_start:
                in_class = False
            else:
                class_start = False
        elif char == '[':
            in_class = True
            class_start = True
        elif char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
        elif char == '|' and depth == 0:
            branches.append(current)
            current = ''
            index += 1
            continue
        current += char
        index += 1
    branches.append(current)
    return [branch for branch in branches if branch]


def _combine_disj(left, right, cap=256):
    if left is None or right is None:
        return None
    merged = left | right
    return merged if len(merged) <= cap else None


def _lit_score(lits):
    min_len = min(len(lit) for lit in lits)
    bucket = 0 if min_len >= 4 else (1 if min_len == 3 else (2 if min_len == 2 else 3))
    return (bucket, len(lits), -min_len)


def _best_conj(left, right):
    if left is None:
        return right
    if right is None:
        return left
    return left if _lit_score(left) <= _lit_score(right) else right


def _seq_literals(nodes):
    """Return a sound frozenset of literals where any match implies at least one literal appears in `text.casefold()`.

    Returns None when no finite necessary literal set is proved; callers then fall back to running the regex directly.
    """
    best = None
    run = []

    def flush():
        nonlocal best, run
        if run:
            best = _best_conj(best, frozenset((''.join(run).casefold(),)))
            run = []

    for op, av in nodes:
        if op is _re_constants.LITERAL:
            run.append(chr(av))
            continue
        flush()
        if op is _re_constants.SUBPATTERN:
            best = _best_conj(best, _seq_literals(av[3]))
        elif op is _re_constants.BRANCH:
            disj = frozenset()
            for alt in av[1]:
                disj = _combine_disj(disj, _seq_literals(alt))
                if disj is None:
                    break
            best = _best_conj(best, disj)
        elif op in _REPEAT_OPS:
            if av[0] >= 1:
                best = _best_conj(best, _seq_literals(av[2]))
        elif op is _re_constants.IN:
            if not (av and av[0][0] is _re_constants.NEGATE) and len(av) <= 8 and all(
                sub_op is _re_constants.LITERAL for sub_op, _ in av
            ):
                best = _best_conj(best, frozenset(chr(sub_av).casefold() for _, sub_av in av))
    flush()
    return best


def _has_groupref(nodes):
    for op, av in nodes:
        if op is _re_constants.GROUPREF or op is _re_constants.GROUPREF_EXISTS:
            return True
        if op is _re_constants.SUBPATTERN and _has_groupref(av[3]):
            return True
        if op is _re_constants.BRANCH and any(_has_groupref(alt) for alt in av[1]):
            return True
        if op in _REPEAT_OPS and _has_groupref(av[2]):
            return True
    return False


def _required_script_bit(lits):
    # Only tag a branch when EVERY literal in its disjunction contains a character of that script.
    for bit in (_SCRIPT_CJK, _SCRIPT_JA, _SCRIPT_KO, _SCRIPT_RU, _SCRIPT_EMOJI, _SCRIPT_LATIN):
        if all(any(_char_script_mask(ch) & bit for ch in lit) for lit in lits):
            return bit
    return 0


class _FastPattern:
    """Sound literal-and-script prefilter around an original compiled regex.

    When any branch passes its necessary condition and matches, the final decision is always delegated to
    `_has_hit(self.orig, ...)` so place-span `finditer` semantics stay identical to the original pattern.
    """
    __slots__ = ('orig', 'flags', 'script_groups', 'unguarded')

    def __init__(self, pattern):
        self.orig = pattern
        self.flags = pattern.flags
        if _has_groupref(_re_parser.parse(pattern.pattern, self.flags).data):
            self.script_groups = ()
            self.unguarded = (pattern,)
            return
        by_script = {}
        unguarded = []
        for branch in _split_top_level(pattern.pattern):
            try:
                parsed = _re_parser.parse(branch, self.flags)
            except re.error:
                self.script_groups = ()
                self.unguarded = (pattern,)
                return
            lits = _seq_literals(parsed.data)
            if lits is None:
                unguarded.append(re.compile(branch, self.flags))
                continue
            lits_t = tuple(sorted(lits))
            bit = _required_script_bit(lits_t)
            by_script.setdefault(bit, []).append((tuple((lit, frozenset(lit)) for lit in lits_t), branch))
        groups = []
        for bit, raw_items in by_script.items():
            uniq_lits = {}
            for lit_pairs, _ in raw_items:
                for lit, req in lit_pairs:
                    uniq_lits[lit] = req
            groups.append((bit, tuple(sorted(uniq_lits.items())), raw_items, [None] * len(raw_items)))
        self.script_groups = tuple(groups)
        self.unguarded = tuple(unguarded)

    def has_hit(self, text, state, get_places):
        text_cf, chars, mask, lit_cache = state
        if mask & _SCRIPT_EDGE:
            return _has_hit(self.orig, text, get_places)
        for branch_pat in self.unguarded:
            if branch_pat.search(text) is not None:
                return _has_hit(self.orig, text, get_places)
        for bit, all_lits, raw_items, compiled_cache in self.script_groups:
            if bit and not (mask & bit):
                continue
            group_hit = False
            for lit, req in all_lits:
                cached = lit_cache.get(lit)
                if cached is None:
                    cached = req <= chars and lit in text_cf
                    lit_cache[lit] = cached
                if cached:
                    group_hit = True
                    break
            if not group_hit:
                continue
            for idx, (lit_pairs, branch) in enumerate(raw_items):
                branch_hit = False
                for lit, req in lit_pairs:
                    cached = lit_cache.get(lit)
                    if cached is None:
                        cached = req <= chars and lit in text_cf
                        lit_cache[lit] = cached
                    if cached:
                        branch_hit = True
                        break
                if not branch_hit:
                    continue
                branch_pat = compiled_cache[idx]
                if branch_pat is None:
                    branch_pat = re.compile(branch, self.flags)
                    compiled_cache[idx] = branch_pat
                if branch_pat.search(text) is not None:
                    return _has_hit(self.orig, text, get_places)
        return False


def _make_state(text_cf):
    chars = frozenset(text_cf)
    return (text_cf, chars, _script_mask(chars, text_cf.isascii()), {})


def _locale_mask_present(language, mask):
    if language == 'ru':
        return bool(mask & _SCRIPT_RU)
    if language == 'ko':
        return bool(mask & (_SCRIPT_KO | _SCRIPT_LATIN))
    if language == 'ja':
        return bool(mask & (_SCRIPT_JA | _SCRIPT_LATIN))
    return bool(mask & _SCRIPT_LATIN)


_FAST_COMPILED = {
    language: {category: _FastPattern(pattern) for category, pattern in categories.items()}
    for language, categories in _COMPILED.items()
}
_FAST_LEXICON = {
    language: {
        category: (
            _FastPattern(raw_pat) if raw_pat is not None else None,
            _FastPattern(folded_pat) if folded_pat is not None else None,
        )
        for category, (raw_pat, folded_pat) in categories.items()
    }
    for language, categories in _SENSITIVE_LEXICON.items()
}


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


def _hits(language, text, views=None, _text_state=None, _view_states=None, _skip=None):
    """Categories whose words appear in `text` outside every place name of that language."""
    if language in _FAST_COMPILED:
        state = _text_state if _text_state is not None else _make_state(text.casefold())
        mask = state[2]
        if language == 'zh' and not (mask & _SCRIPT_CJK):
            return set()
        if language == 'en' and not (mask & (_SCRIPT_LATIN | _SCRIPT_JA | _SCRIPT_KO | _SCRIPT_EMOJI | _SCRIPT_EDGE)):
            return set()
        cached = None

        def get_places():
            nonlocal cached
            if cached is None:
                cached = _place_spans(_PLACES[language], text)
            return cached

        found = set()
        for category, fast_pat in _FAST_COMPILED[language].items():
            if _skip is not None and category in _skip:
                continue
            if fast_pat.has_hit(text, state, get_places):
                found.add(category)
            elif language == 'en' and category == 'religion' and (mask & (_SCRIPT_LATIN | _SCRIPT_EDGE)):
                text_cf, chars, _, lit_cache = state
                if mask & _SCRIPT_EDGE:
                    may_attend = True
                else:
                    may_attend = False
                    for lit, req in _ATTEND_ITEMS:
                        hit = lit_cache.get(lit)
                        if hit is None:
                            hit = req <= chars and lit in text_cf
                            lit_cache[lit] = hit
                        if hit:
                            may_attend = True
                            break
                if may_attend and _has_en_religion_attend(text, get_places):
                    found.add(category)
        return found
    categories = _FAST_LEXICON.get(language)
    if categories is None:
        return set()
    raw_view, folded_view = views if views is not None else normalize_sensitive_text(text)
    if _view_states is not None:
        raw_state, folded_state = _view_states
    else:
        raw_state = _make_state(raw_view)
        folded_state = raw_state if folded_view is raw_view else _make_state(folded_view)
    if not _locale_mask_present(language, raw_state[2]):
        return set()
    place_pattern = _SENSITIVE_PLACES.get(language)
    raw_cached = None
    folded_cached = None

    def get_raw_places():
        nonlocal raw_cached
        if raw_cached is None:
            places, starts = _place_spans(place_pattern, raw_view)
            if language in ('fr', 'es', 'de'):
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
            if language in ('fr', 'es', 'de'):
                en_fold, _ = _place_spans(_EN_PLACES, folded_view)
                places, starts = _merge_spans(places + en_fold)
            folded_cached = (places, starts)
        return folded_cached

    found = set()
    for category, (raw_pat, folded_pat) in categories.items():
        if _skip is not None and category in _skip:
            continue
        if raw_pat is not None and raw_pat.has_hit(raw_view, raw_state, get_raw_places):
            found.add(category)
        elif folded_pat is not None:
            if folded_view is raw_view and raw_pat is not None and raw_pat.orig.pattern == folded_pat.orig.pattern:
                continue
            if folded_pat.has_hit(folded_view, folded_state, get_folded_places):
                found.add(category)
    return found


def private_categories(text, languages=SUPPORTED_LOCALES):
    """The private categories `text` speaks of, using the word list of each language in `languages`; every category
    when `text` is not a str (fails closed, as `sensitive(None)` does)."""
    if type(text) is not str:
        return frozenset(CATEGORIES)
    if not text.strip():
        return frozenset()
    is_ascii = text.isascii()
    has_i18n = any(lang in _FAST_LEXICON for lang in languages)
    if is_ascii:
        text_cf = text.lower()
        text_state = _make_state(text_cf)
        views = (text_cf, text_cf) if has_i18n else None
        view_states = (text_state, text_state) if has_i18n else None
        space_views = None
        space_states = None
    else:
        text_state = _make_state(text.casefold()) if any(lang in _FAST_COMPILED for lang in languages) else None
        if has_i18n:
            views = normalize_sensitive_text(text)
            raw_view, folded_view = views
            raw_state = _make_state(raw_view)
            folded_state = raw_state if folded_view is raw_view else _make_state(folded_view)
            view_states = (raw_state, folded_state)
            if '\u2026' in text:
                space_views = normalize_sensitive_text(text.replace('\u2026', ' '))
                s_raw, s_fold = space_views
                s_raw_state = _make_state(s_raw)
                s_fold_state = s_raw_state if s_fold is s_raw else _make_state(s_fold)
                space_states = (s_raw_state, s_fold_state)
            else:
                space_views = None
                space_states = None
        else:
            views = None
            view_states = None
            space_views = None
            space_states = None
    found = set()
    for language in languages:
        found |= _hits(language, text, views, _text_state=text_state, _view_states=view_states, _skip=found)
        if space_views is not None and language in _FAST_LEXICON:
            found |= _hits(language, text, space_views, _text_state=text_state, _view_states=space_states, _skip=found)
    return frozenset(found)
