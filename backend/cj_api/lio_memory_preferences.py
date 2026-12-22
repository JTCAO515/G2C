"""Explicit preference language supported by the synthetic Lio pilot."""
import json
from pathlib import Path
import re
import unicodedata


_EN = r"(?:I (?:(?:usually|always|generally) )?(?:prefer|like|enjoy) |prefers? )?"
_ZH = r'(?:我(?:旅行时|旅游时)?(?:平时|通常|一般|一直)?(?:更)?(?:喜欢|偏爱|偏好|习惯|更爱))?'
_INTEREST_EN = r'(?:art|museums?|architecture|history|nature|scenic walks|food markets|local food)'
_INTEREST_ZH = r'(?:博物馆|美术馆|艺术|建筑|历史|自然风景|城市漫步|美食|菜市场)'
_REMEMBER = re.compile(r'^(?:(?:请(?:帮我)?)?记住[，、：:\s]*|(?:please )?remember(?: that)?[,:\s]+)', re.I)
_TRAVEL_QUALIFIER = re.compile(r' (?:when I travel|when travelling|when traveling)$', re.I)


def _forms(english, chinese, *, extra=''):
    forms = (_EN + '(?P<en>' + english + ')', _ZH + '(?P<zh>' + chinese + ')')
    return re.compile('|'.join((*forms, extra) if extra else forms), re.IGNORECASE)


_FORMS = {
    'travel.pace': _forms(
        r'(?:a )?(?:slow(?:er)?|fast(?:er)?|relaxed|leisurely) (?:travel pace|pace|trips?)|'
        r'(?:slow|fast)[- ]paced trips?|fewer stops (?:in|per) a? ?day|'
        r'no more than (?:one|two|three|[1-3]) sights a day',
        r'(?:慢节奏|快节奏)(?:(?:的)?(?:旅行|行程|旅游))?|(?:轻松|悠闲)(?:的)?(?:旅行|行程|旅游)|'
        r'每天(?:只|最多)(?:一|两|二|三|[1-3])个景点',
    ),
    'travel.budget': _forms(
        r'(?:budget[- ]friendly|moderate[- ]budget) trips?|'
        r'(?:a |an )?(?:luxury|luxurious|upscale) (?:trips?|travel(?: experiences?)?|vacations?|holidays?)|'
        r'(?:a )?budget (?:of )?(?:about |around |under )?[0-9]{1,5} (?:yuan|CNY|RMB|USD) (?:per|a) day',
        r'(?:经济实惠|中等预算|高预算|豪华|奢华|高端)(?:的)?(?:旅行|行程|旅游)(?:体验)?|'
        r'旅行预算(?:通常|一般)?(?:为|是)?每天[0-9]{1,5}元',
        extra=r'I usually budget [0-9]{1,5} (?:yuan|CNY|RMB|USD) (?:per|a) day',
    ),
    'lodging.style': _forms(
        r'(?:(?:staying|to stay) (?:at|in) )?(?:budget|boutique|central|quiet|upscale|luxury|luxurious|family-friendly) hotels?',
        r'(?:住)?(?:经济型|精品|市中心的|安静的|高档|豪华|奢华|家庭友好型)(?:的)?(?:酒店|住宿)',
    ),
    'travel.interests': _forms(
        _INTEREST_EN + r'(?: and ' + _INTEREST_EN + r')?',
        _INTEREST_ZH + r'(?:(?:和|、)' + _INTEREST_ZH + r')?',
    ),
    'diet.spicy': _forms(
        r'(?:mild|non[- ]spicy|spicy|not too spicy) food',
        r'(?:吃辣|不吃辣|少辣|微辣|口味清淡|清淡(?:的)?口味|辛辣(?:的)?食物)',
        extra=r"I (?:don't like|avoid) spicy food|no spicy food|我(?:平时|通常)?(?:不吃辣|吃辣)",
    ),
    'diet.taste': _forms(
        r'(?:sweet|savory|sour|salty) (?:food|flavo[u]?rs?)|(?:Cantonese|Sichuan|local) (?:food|cuisine)',
        r'(?:甜口|咸口|酸口|甜味|咸味|酸味|粤菜|川菜|当地菜|当地美食)',
    ),
    'quiet.entrance': _forms(
        r'(?:using )?(?:the )?quiet(?:er)? entrances?(?: (?:at|to) (?:parks|attractions|museums))?',
        r'(?:从|走|使用)?(?:比较)?安静的入口(?:进景点|进入景点)?',
    ),
}

# #2000 (M-2): health (allergy, illness, disability, mobility, pregnancy, medication) and religion (faith, halal /
# kosher / fasting, places of worship, "no pork" style diet rules) never become a memory candidate. The seven slots
# above are already ordinary tastes and habits; this is a second, independent gate over the WHOLE original turn and
# over the entry itself, so a sensitive word anywhere makes the turn yield nothing, whatever the model proposed.
# Allergies stay only in the phone-local show card. The match is deliberately broad: a missed preference costs one
# tap; a remembered diagnosis or faith costs trust. Travel-only words (a "temple" to visit) are not on the list.
_SENSITIVE = re.compile(
    r'起疹|疹子|皮疹|荨麻疹|蕁麻疹|休克|anaphyla|'
    # Exclude only the travel terms so a rash under a rash guard still counts.
    r'(?<![a-z])(?:(?<!(?<![a-z])bee[ -])hives|epi-?pens?|rashes|rash(?![ -]guards?(?![a-z])))(?![a-z])|'
    r'(?:嘴|唇|脣|脸|臉|喉|嗓子|舌)[^。？！?!，,]{0,12}[肿腫]|'
    # Allow short modifiers in either order, without counting ocean swells on their own.
    r"(?<![a-z])(?:lips?|mouth|face|throat|tongue)(?:['’]s)?(?:\s+[a-z]{1,16}){0,4}[\s-]+"
    r'(?:swell(?:s|ing|ed)?|swollen)(?![a-z])|'
    r'(?<![a-z])(?:swollen|swelling)(?:\s+[a-z]{1,16}){0,4}[\s-]+(?:lips?|mouth|face|throat|tongue)(?![a-z])|'
    r'过敏|過敏|敏感体质|哮喘|糖尿病|高血压|心脏病|癌|病史|疾病|生病|患有|患者|胃病|肠胃|肠炎|癫痫|抑郁|焦虑症|精神疾病|精神类|失眠|药|'
    r'怀孕|孕妇|孕期|哺乳|残疾|残障|行动不便|行动困难|腿脚不便|轮椅|拐杖|助行|视障|盲人|听障|耳聋|乳糖不耐|麸质|乳糜|'
    r'透析|手术|康复|医疗|医生|就医|诊断|低糖|无糖|忌口|'
    r'宗教|信仰|信教|教徒|穆斯林|回教|伊斯兰|清真|斋月|开斋|礼拜|祷告|祈祷|佛教|佛祖|拜佛|信佛|基督|天主|耶稣|教会|犹太|印度教|锡克|道教|'
    r'不吃猪|不吃牛|不吃荤|吃素|素食|斋戒|洁食|'
    r'(?:吃|守|持)斋|斋饭|斋期|视力|听力|晕车|晕船|近视|散光|\boperations?\b|recover(?:ing|y)|\blent\b|\bcane\b|(?<!fast )(?<!slow )(?<!avid )(?<!keen )(?<!johnnie )\bwalker\b|\bfasting\b|'
    r'有孕|孕在身|身体不好|身体不太好|腿(?:脚)?(?:不好|不便|疼|痛|有问题)|膝(?:盖)?(?:不好|疼|痛|有问题)|腰(?:不好|疼|痛|有问题)|关节|痛风|溃疡|高血糖|心脏|化疗|头疼|头痛|耳聋|聋哑|失聪|失明|全盲|盲童|无障碍|自闭|多动症|'
    r'念经|诵经|礼佛|佛门|拜拜(?!肉)|安息日|耆那|周五不吃肉|斋日|'
    r'chemo|arthritis|\bdeaf\b|\bblind\b(?! (?:tasting|date|box))|\bautis|\badhd\b|accessib(?!le (?:price|pric|cost|fare))|\bbad (?:back|knee|knees|leg|legs)\b|can.?t (?:climb|walk)|shabbat|\bjain\b|pescatarian|on fridays|\bkosher\b|'
    r'allerg|asthma|diabet|hypertension|blood pressure|heart (?:disease|condition)|cancer|chronic|disease|illness|medical|'
    r'medicat|medicine|prescription|\bpills?\b|diagnos|disabilit|disabled|wheelchair|mobility|walking (?:aid|stick)|crutch|'
    r'pregnan|nursing mother|breastfeed|depress|anxiety disorder|mental health|epilep|dialysis|surgery|injur|'
    r'gluten|celiac|lactose|intoleran|'
    r'\bulcers?\b|stomach (?:ache|pain|problem|trouble|issue|upset|hurts?|condition)|\bgastr(?!onom|opub)|\bibs\b|crohn|colitis|reflux|\bgout\b|'
    r'insomnia|sleep (?:apnea|problem|disorder|badly|issue)|can.?t sleep|cannot sleep|migraine|vertigo|\bdizz(?:y|iness)\b|nausea|\bnauseous\b|'
    r'hearing (?:loss|aid|impair)|vision (?:loss|impair)|poor eyesight|glaucoma|cataract|colou?r.?blind|'
    r'bipolar|schizophren|\bptsd\b|panic attack|eating disorder|osteopor|\bwalkers\b|rollator|'
    r'religio|faith|muslim|islam|halal|ramadan|fasting|prayer|\bpray|church|mosque|synagogue|buddhis|christian|'
    r'catholic|jewish|kosher|hindu|\bsikh|taoist|no pork|(?:don.?t|do not|never) eat (?:pork|beef)|vegetarian|vegan|'
    # More ways to write an allergy (#3326): the word split by a space, a hyphen or a zero-width character, "sensitive" and
    # "reaction" for a food, a swelling without the body part, 气喘, adrenaline and the pen, pinyin, other languages, and a
    # food named by what the traveler does not eat. Only added: nothing above is changed.
    r'[过過][\s\-_·.\u200b-\u200d\u2060\ufeff]{1,3}敏|致敏|敏感體質|[对對][^。？！?!，,]{1,12}敏感|[对對][^。？！?!，,]{1,12}有反[应應]|(?:过激|過激|不良)反[应應]|'
    r'(?:会|就|便|容易|一吃|一碰|一喝)[^。？！?!，,]{0,6}[肿腫]|氣喘|气喘|喘不过气|喘不過氣|呼吸困[难難]|'
    r'(?:不吃|不能吃|不可以吃|不能碰|碰不得|吃不了|忌)(?:花生|[坚堅]果|核桃|腰果|杏仁|[虾蝦蟹贝貝]|[鱼魚]|[鸡雞鸭鴨]?蛋|[\u725b]?奶|乳|小[麦麥]|[麦麥]|面筋|麵筋|[大黄黃]豆|芝麻|海[鲜鮮]|芒果|[猕獼]猴桃)|'
    r'(?<![a-z])(?:epi[\s\-]+pens?|adrenalin(?:e)?|auto[\s\-]?injectors?|sensitiv(?:e|ity) to|reacts? to|reaction to|alergi[ac]|'
    r'al[ée]rgic[oa]|guo[\s\-]?min|(?:can.?t|cannot|don.?t|do not|never|avoid|no)\s+(?:eat\s+|have\s+|touch\s+)?'
    r'(?:peanuts?|nuts?|shellfish|shrimps?|prawns?|crabs?|fish|eggs?|dairy|milk|wheat|soy|sesame|seafood|mango))(?![a-z])|'
    r'アレルギー|알레르기|(?:🚫|⛔|❌|⚠️?)\s*(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤)|'
    # Second round, from the review of this PR: more foods and orders of words for "does not eat", "has a reaction" without
    # "to", intolerance, more split and mixed spellings, plurals and other spellings in other languages, and emoji with the
    # prohibition after the food. Still only added.
    r'[过過][\u00ad\u180e\u2061\ufe0f－–—~～、…]{1,3}敏|[过過]了敏|gu[oò]\s*m[iǐ]n|敏感[体體][质質]|喘不[上过過][气氣]|透不[过過][气氣]|呼吸不畅|'
    r'有反[应應]|反[应應](?:很大|严重|剧烈|強烈|强烈)|不耐[受]|'
    r'(?:不吃|不喝|不能吃|不能喝|不可以吃|不能碰|不碰|碰不得|沾不得|吃不得|吃不了|喝不了|别放|不要放|不要加|请不要加|請不要加|不要有|不能有|不要|去掉|忌)(?:任何|一点|一點)?(?:花生|[坚堅]果|核桃|腰果|杏仁|[虾蝦蟹贝貝]|螃蟹|龙虾|龍蝦|甲[壳殼]|生[蚝蠔]|牡[蛎蠣]|蛤蜊|[鱿魷]鱼|墨鱼|章鱼|扇贝|[鱼魚]|[鸡雞鸭鴨]?蛋|[\u725b]?奶|乳|小[麦麥]|[麦麥]|荞麦|蕎麥|面筋|麵筋|[大黄黃]豆|芝麻|海[鲜鮮]|芒果|[猕獼]猴桃)|(?:花生|[坚堅]果|核桃|腰果|杏仁|[虾蝦蟹贝貝]|螃蟹|龙虾|龍蝦|甲[壳殼]|生[蚝蠔]|牡[蛎蠣]|蛤蜊|[鱿魷]鱼|墨鱼|章鱼|扇贝|[鱼魚]|[鸡雞鸭鴨]?蛋|[\u725b]?奶|乳|小[麦麥]|[麦麥]|荞麦|蕎麥|面筋|麵筋|[大黄黃]豆|芝麻|海[鲜鮮]|芒果|[猕獼]猴桃)(?:都|也)?(?:不能吃|不能碰|不能沾|吃不了|不行|不可以|不能)|'
    r'(?<![a-z])(?:epinephrine|auvi-?q|food sensitiv\w*|react(?:ed|s)?\s+(?:badly\s+)?to|'
    r'(?:peanut|nut|dairy|egg|gluten|shellfish|soy|sesame|milk|wheat)[\s-]free|alergias?|al[ée]rgic(?:o|a|os|as)|alergi(?:co|cos)|'
    r'(?:can.?t|cannot|don.?t|do not|never|avoid|no)\s+(?:(?:eat|have|touch|take)\s+)?(?:any\s+)?'
    r'(?:tree\s+nuts?|lobsters?|oysters?|clams?|squid|buckwheat|mustard|mussels?|scallops?|'
    r'peanuts?|nuts?|shellfish|shrimps?|prawns?|crabs?|fish|eggs?|dairy|milk|wheat|soy|sesame|seafood))(?![a-z])|알러지|'
    r'(?:🚫|⛔|❌|⚠|🙅)\ufe0f?\s*(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤|🦪|🦑|🐙|🍳|🧀|🍞|🥥|🐚)|(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤|🦪|🦑|🐙|🍳|🧀|🍞|🥥|🐚)\s*(?:🚫|⛔|❌)|(?:不要|不能|不吃)\s*(?:🥜|🌰|🦐|🦞|🦀|🐟|🥚|🥛|🌾|🫘|🍤|🦪|🦑|🐙|🍳|🧀|🍞|🥥|🐚)|'
    # Traditional Chinese medical/health wordings (#3428); only added, nothing above is changed.
    r'高血壓|心臟|腸胃|腸炎|癲癇|抑鬱|憂鬱|焦慮|精神類|藥|懷孕|孕婦|殘疾|殘障|行動不便|行動困難|腿腳不便|輪椅|'
    r'視障|聽障|耳聾|麩質|手術|康復|復健|醫療|醫生|醫師|就醫|診斷|醫院|診所|處方|無糖|視力|聽力|暈車|暈船|近視|'
    r'身體不(?:太)?好|腿[脚腳]?(?:不好|不便|疼|痛|有[问問][题題])|膝[盖蓋]?(?:不好|疼|痛|有[问問][题題])|腰(?:不好|疼|痛|有[问問][题題])|'
    r'關節|痛風|潰瘍|化療|頭疼|頭痛|聾啞|失聰|無障礙|自閉|多動症|洗腎|急診|門診|住院|病患|'
    r'高反|高原反[应應]|[贫貧]血|低血糖|崴了|崴[脚腳]|椎[间間][盘盤]|幽[闭閉]恐[惧懼]|胃不好|乙肝|胰[岛島]\u7d20|'
    r'(?:我|腿|[脚腳]|手|腰|膝[盖蓋])[^，。,？?]{0,3}受[伤傷]|'
    r'呼吸不暢|反[应應](?:很大|嚴重|劇烈)',
    re.IGNORECASE)


_FORMAT_CHARS_RE = re.compile(r'[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe0e\ufe0f\ufeff]')
_LATIN_EXT_RE = re.compile(r'[\u00c0-\u024f\u1e00-\u1eff\u0300-\u036fœæ]')
_APOS_MAP = str.maketrans({'\u2019': "'", '\u2018': "'", '\u02bc': "'", '\u2032': "'"})


def _strip_format_chars(text):
    if _FORMAT_CHARS_RE.search(text) is None:
        return text
    return ''.join(
        ch for ch in text
        if unicodedata.category(ch) != 'Cf' and ch not in ('\u180e', '\u3164', '\ufe0e', '\ufe0f', '\u034f')
    )


def _fold_latin_accents(text):
    """Strip combining marks on Latin characters only, leaving Cyrillic й, Japanese voiced kana, and Hangul intact."""
    if _LATIN_EXT_RE.search(text) is None:
        return text
    out = []
    in_latin = False
    for ch in text:
        code = ord(ch)
        if (0x0041 <= code <= 0x005a) or (0x0061 <= code <= 0x007a):
            out.append(ch)
            in_latin = True
        elif 0x00c0 <= code < 0x0250 or 0x1e00 <= code <= 0x1eff:
            for part in unicodedata.normalize('NFD', ch):
                if unicodedata.category(part) != 'Mn':
                    out.append(part)
            in_latin = True
        elif in_latin and unicodedata.category(ch) == 'Mn':
            continue
        else:
            out.append(ch)
            in_latin = False
    return ''.join(out).replace('œ', 'oe').replace('æ', 'ae')


def normalize_sensitive_text(text):
    """Return (raw_view, folded_view) for multi-script sensitive matching (strip Cf/fillers/ellipsis, NFKC, casefold, ё->е)."""
    stripped = _strip_format_chars(text)
    if '\u2026' in stripped:
        stripped = stripped.replace('\u2026', '')
    nfkc = unicodedata.normalize('NFKC', stripped)
    raw_view = nfkc.casefold().translate(_APOS_MAP).replace('ё', 'е')
    return raw_view, _fold_latin_accents(raw_view)


def _compile_lexicon():
    path = Path(__file__).with_name('sensitive_lexicon.v1.json')
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != 'g2c-sensitive-lexicon.1':
        raise ValueError('unexpected sensitive lexicon schema')
    by_locale = {}
    sensitive_by_locale = {}
    for locale, categories in data['locales'].items():
        compiled_categories = {}
        raw_sensitive, folded_sensitive = [], []
        for category, spec in categories.items():
            raw_parts = tuple(spec.get('raw_patterns', ()))
            folded_parts = tuple(spec.get('patterns', ()))
            raw_pat = re.compile('|'.join(raw_parts), re.IGNORECASE) if raw_parts else None
            folded_pat = re.compile('|'.join(folded_parts), re.IGNORECASE) if folded_parts else None
            compiled_categories[category] = (raw_pat, folded_pat)
            if category in ('health', 'religion'):
                raw_sensitive.extend(raw_parts)
                folded_sensitive.extend(folded_parts)
        by_locale[locale] = compiled_categories
        sensitive_by_locale[locale] = (
            re.compile('|'.join(raw_sensitive), re.IGNORECASE) if raw_sensitive else None,
            re.compile('|'.join(folded_sensitive), re.IGNORECASE) if folded_sensitive else None,
        )
    places = {
        locale: re.compile('|'.join(parts), re.IGNORECASE)
        for locale, parts in data.get('places_allowlist', {}).items()
        if parts
    }
    return sensitive_by_locale, by_locale, places


_HAS_LATIN_RE = re.compile(r'[A-Za-z\u00c0-\u024f\u1e00-\u1effœæ]')
_HAS_CYRILLIC_RE = re.compile(r'[\u0400-\u04ff]')
_HAS_HANGUL_RE = re.compile(r'[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]')
_HAS_CJK_OR_KANA_RE = re.compile(r'[\u3040-\u30ff\u3400-\u9fff]')


def _locale_script_present(locale, text):
    if locale == 'ru':
        return _HAS_CYRILLIC_RE.search(text) is not None
    if locale == 'ko':
        return _HAS_HANGUL_RE.search(text) is not None or _HAS_LATIN_RE.search(text) is not None
    if locale == 'ja':
        return _HAS_CJK_OR_KANA_RE.search(text) is not None or _HAS_LATIN_RE.search(text) is not None
    return _HAS_LATIN_RE.search(text) is not None


_SENSITIVE_I18N_BY_LOCALE, _SENSITIVE_LEXICON, _SENSITIVE_PLACES = _compile_lexicon()


def _sensitive_i18n(views):
    raw_view, folded_view = views
    for locale, (raw_pat, folded_pat) in _SENSITIVE_I18N_BY_LOCALE.items():
        if not _locale_script_present(locale, raw_view):
            continue
        if raw_pat is not None and raw_pat.search(raw_view) is not None:
            return True
        if folded_pat is not None and folded_pat.search(folded_view) is not None:
            return True
    return False


_FR_SLOW_PACE_RE = re.compile(r'(\b(?:rythme|allure|tempo)[ \t\u00a0]+)lent\b', re.IGNORECASE)


def sensitive(text):
    """True when text mentions health or religion (see above)."""
    if type(text) is not str:
        return True
    if _SENSITIVE.search(_FR_SLOW_PACE_RE.sub(r'\1    ', text)) is not None:
        return True
    if _sensitive_i18n(normalize_sensitive_text(text)):
        return True
    if '\u2026' in text:
        return _sensitive_i18n(normalize_sensitive_text(text.replace('\u2026', ' ')))
    return False


PREFERENCE_SLOTS = frozenset(_FORMS)
_EXISTING_SLOTS = frozenset({'diet.spicy', 'quiet.entrance'})


def _value(form, text):
    text = _REMEMBER.sub('', text.strip()).rstrip('.。!！')
    text = _TRAVEL_QUALIFIER.sub('', text)
    match = form.fullmatch(text)
    if match is None:
        return None
    value = (match['en'] or match['zh'] or match[0]).casefold()
    if value.startswith(('慢节奏', '快节奏')):
        return value[:3]
    return value.removeprefix('a ')


def allows_pilot_preference_write(command):
    # #2038 (decided 2026-11-28, privacy first): every slot, the two older ones included, takes a write only when the
    # text is a supported statement of that slot (`_value`), and never when it is sensitive. Text that is not a health or
    # faith word but has nothing to do with the slot ("my stomach hurts" in diet.spicy) is not written: one missed
    # preference costs a tap, a wrong one costs trust.
    if sensitive(command.text):
        return False
    form = _FORMS.get(command.slot)
    if form is None or _value(form, command.text) is None:
        return False
    return command.slot in _EXISTING_SLOTS or command.kind == 'preference'


def explicit_pilot_preference(text, slots):
    """Resolve one complete statement within the newly approved pilot slots."""
    if sensitive(text):
        return None
    statement = _REMEMBER.sub('', text.strip())
    matches = [slot for slot in slots
               if slot in PREFERENCE_SLOTS - _EXISTING_SLOTS and _value(_FORMS[slot], statement) is not None]
    return (matches[0], statement) if len(matches) == 1 else None


def _statements(text):
    return [part.strip() for part in re.split(r'(?<=[.!。！])\s+|[。！]', text) if part.strip()]


def stated_slots(text):
    """R-0 (#2660): the slots of `text` when every sentence of it is, whole, a supported statement of some slot (the
    forms `_value` accepts, all seven slots), else (). Nothing else may be in it: a mixed message ("记住我喜欢慢节奏，给我一个三天
    行程", "remember we are vegetarian and pick a restaurant") gives (). Sensitive text is the caller's own question."""
    statements = _statements(_REMEMBER.sub('', text.strip()))
    found = []
    for statement in statements:
        slots = [slot for slot, form in _FORMS.items() if _value(form, statement) is not None]
        if not slots:
            return ()
        found.append(slots[0])
    return tuple(found)


def explicit_pilot_preferences(text, slots, *, max_entries):
    """Resolve a whole allowed statement or independent, fully supported statements."""
    single = explicit_pilot_preference(text, slots)
    if single is not None:
        return (single,)
    statements = _statements(text)
    if not statements or len(statements) > max_entries:
        return None
    found = []
    seen = set()
    for statement in statements:
        preference = explicit_pilot_preference(statement, slots)
        if preference is None or preference[0] in seen:
            return None
        seen.add(preference[0])
        found.append(preference)
    return tuple(found)


# #2065: a turn that mixes one preference with a request ("我不吃辣，帮我规划北京三天行程") used to yield nothing, because
# every statement had to be a preference. Such a turn now counts only when it is built from a closed set of clause kinds
# (review b5a207ef: a blacklist of bad words let reported speech, "别记", translation and self-correction through):
#   - the preference: a first-person statement of the slot that begins with 我 or I (`_stated_value`); no bare value,
#     no subjectless "prefers …" / "no spicy food", no budget figure without 我;
#   - optionally, right before it, a lone "记住" / "remember" clause;
#   - other first-person statements of any slot (they must not conflict with this slot's value);
#   - plain requests that the closed `_REQUEST` grammar consumes entirely (帮我规划北京三天行程, 成都有什么好吃的,
#     plan Hangzhou for two days, any tips for Beijing), and greetings or thanks on their own (`_SMALL_TALK`).
# Any other clause (他说, 比如, 别记, 用英文怎么说, 说错了, 对吧, 我是回民, 这一次预算有限 …) voids the mixed rule. The
# forms and the sensitive gate are unchanged and still cover the whole turn.
_CLAUSE = re.compile(r'((?:[^，,；;。！!？?\n.]|\.(?![\s]|$))+)((?:[，,；;。！!？?\n]|\.(?=\s|$)|\s)*)')
_QUESTION_END = re.compile(r'(?:吗|呢|么|嘛)\s*$')
_FIRST_PERSON = re.compile(r"(?:我(?!们)|I(?:'m|’m)?\s)", re.IGNORECASE)
_REMEMBER_ALONE = re.compile(r'(?:(?:请(?:帮我)?)?记住|(?:please )?remember(?: that)?)', re.IGNORECASE)
# A plain request clause is one that a small closed grammar consumes entirely (review 61a3c947: matching a travel word
# anywhere and blacklisting the rest let translation, role-play and health errands back in under new words). Only a
# connective, a polite helper, a planning verb, a well-known destination, a time word, a duration and a trip noun may
# appear; anything else ("按这个设定", "日文表达", "术后恢复期的", "for this character", "for my knee") is not a plain
# request and voids the mixed rule. A destination outside `_CITY` only costs a missed "记住" button.
_CITY = (r'(?:西双版纳|哈尔滨|张家界|景德镇|九寨沟|北京|上海|广州|深圳|成都|重庆|杭州|西安|南京|苏州|武汉|长沙|厦门|青岛|'
         r'桂林|昆明|大理|丽江|三亚|海口|天津|沈阳|大连|济南|郑州|洛阳|合肥|黄山|南昌|福州|泉州|贵阳|南宁|拉萨|兰州|敦煌|'
         r'西宁|太原|平遥|承德|扬州|无锡|宁波|绍兴|乌镇|阳朔|香港|澳门|珠海|潮州|乐山|婺源)')
_CITY_EN = (r'(?:xishuangbanna|zhangjiajie|jingdezhen|jiuzhaigou|guangzhou|huangshan|hong kong|zhengzhou|chongqing|'
            r'dunhuang|nanchang|shanghai|yangzhou|shenyang|hangzhou|chaozhou|shaoxing|changsha|quanzhou|shenzhen|'
            r'yangshuo|nanjing|luoyang|harbin|pingyao|kunming|beijing|nanning|chengdu|lanzhou|qingdao|chengde|lijiang|'
            r'tianjin|taiyuan|guiyang|wuzhen|ningbo|guilin|fuzhou|leshan|xiamen|xining|suzhou|wuyuan|haikou|dalian|'
            r'zhuhai|sanya|macau|macao|hefei|jinan|wuhan|xi\'?an|wuxi|dali|lhasa)')
_NUMBER = r'(?:[0-9]+|[一二三四五六七八九十两]+)'
_DURATION = rf'(?:{_NUMBER}\s*[天日](?:{_NUMBER}\s*[晚夜])?|{_NUMBER}\s*晚)'
_WHEN = r'(?:下(?:个)?(?:周|月|星期)(?:末)?|明天|后天|周末|月底|月初|国庆|五一|春节)'
_TRIP_NOUN = (r'(?:行程|路线|攻略|计划|安排|旅行|旅游|日游|游|玩法|景点|美食|好吃的|好玩的|小吃|餐厅|饭店|馆子|'
              r'酒店|住宿|住处|民宿)')
_ZH_TAIL = rf'(?:{_WHEN})?(?:{_CITY})?(?:玩|逛)?(?:{_DURATION})?(?:的)?(?:{_TRIP_NOUN})?'
_EN_DURATION = r'(?:[0-9]+|one|two|three|four|five|six|seven|a couple of|a few) (?:days?|nights?)|a weekend'
_EN_TAIL = (rf'(?: (?:me|us))?(?: (?:a|an|some|the))?(?: {_EN_DURATION}| [0-9]+[- ]day)?'
            r'(?: (?:trip|itinerary|plan|route|day trip|restaurants?|hotels?|food|places|things to do|sights|'
            r'attractions))?'
            rf'(?: (?:(?:to|for|in|around) )?{_CITY_EN})?(?: (?:for|in) (?:{_EN_DURATION}))?(?: for (?:me|us))?')
_REQUEST = re.compile(
    r'(?:所以|那|那么|然后|另外|顺便)?\s*(?:'
    rf'(?:请|麻烦|能不能|能否|可以|可不可以|你能)?\s*(?:帮我们?|给我们?|帮忙|替我们?)?\s*'
    rf'(?:规划|安排|推荐|介绍|看看|看一下|找|查|排|设计|做|出)(?:一下|一个|个|一份|份|几个|几家|一些)?{_ZH_TAIL}|'
    rf'(?:我们?)?{_WHEN}?(?:想|打算|准备|计划|要)?(?:去|来|到|在){_CITY}(?:玩|逛|待|住)?(?:{_DURATION})?(?:的)?'
    rf'(?:{_TRIP_NOUN}|怎么(?:玩|安排|走))?|'
    rf'(?:我们?)?(?:第一次|头一次)来{_CITY}|'
    rf'{_CITY}?(?:{_DURATION})?(?:有什么|有哪些|有啥)(?:好吃的|好玩的|推荐|景点|美食|小吃)?|'
    rf'(?:{_CITY}(?:到{_CITY})?)?怎么(?:去|走|玩|逛|安排)|{_CITY}(?:玩几天|玩多久)|'
    rf'{_CITY}?(?:{_WHEN}|晚上|中午|早上|早餐|午饭|晚饭)?(?:吃什么|吃啥|玩什么|玩啥|去哪(?:儿|里)?(?:玩)?)|'
    rf'{_WHEN}?{_CITY}(?:{_DURATION})?(?:的)?(?:{_TRIP_NOUN})?'
    r')'
    r'|(?:so |and |then |also )?(?:'
    r'(?:please |pls |can you |could you |would you )?'
    r'(?:plan|recommend|suggest|find|book|arrange|organi[sz]e|help (?:me |us )?(?:plan|find|book|arrange)|'
    rf'make (?:a |me a |us a )?(?:plan|itinerary|schedule)(?: for)?){_EN_TAIL}|'
    rf'(?:any )?(?:tips|ideas|suggestions|recommendations)(?: for {_CITY_EN})?|'
    rf'what (?:should (?:i|we)|to|can (?:i|we)) (?:do|see|eat|visit)(?: in {_CITY_EN})?(?: for (?:{_EN_DURATION}))?|'
    rf'where (?:should (?:i|we)|to|can (?:i|we)) (?:go|eat|stay)(?: in {_CITY_EN})?(?: for (?:{_EN_DURATION}))?|'
    rf'how (?:do (?:i|we)|to|can (?:i|we)) get to {_CITY_EN}(?: from {_CITY_EN})?|'
    rf'(?:i\'?m|we\'?re|i am|we are) (?:going|heading|travel(?:l)?ing) to {_CITY_EN}'
    rf'(?: (?:next week|next month|tomorrow|this weekend))?(?: for (?:{_EN_DURATION}))?|'
    rf'{_CITY_EN}(?: (?:for|in) (?:{_EN_DURATION}))?'
    r')', re.IGNORECASE)
_SMALL_TALK = re.compile(r'(?:你好|您好|嗨|哈喽|谢谢|多谢|lio|hi|hello|hey|thanks|thank you)[啊呀呢哦~～]*', re.IGNORECASE)


def _request(clause):
    return _REQUEST.fullmatch(re.sub(r'\s+', ' ', clause.strip()).rstrip('.。!！~～')) is not None


def _stated_value(form, clause):
    """The slot value of a first-person statement clause that begins with 我 or I ("我不吃辣", "I prefer luxury
    hotels", "记住我喜欢川菜"), else None. A bare value ("豪华酒店") is a statement only when it is the whole turn (the
    old rule); inside a mixed turn it may be a question's topic ("豪华酒店，三晚多少钱"), so it never counts here."""
    text = _REMEMBER.sub('', clause.strip())
    if _FIRST_PERSON.match(text) is None:
        return None
    if form.fullmatch(_TRAVEL_QUALIFIER.sub('', text.rstrip('.。!！'))) is None:
        return None
    return _value(form, clause)


def _stated_any(clause):
    return any(_stated_value(form, clause) is not None for form in _FORMS.values())


def _mixed_values(form, original):
    """Values of the slot stated in a mixed turn, or None when any clause is not one of the allowed kinds."""
    clauses = [(clause, end) for clause, end in _CLAUSE.findall(original) if clause.strip()]
    values = set()
    for index, (clause, end) in enumerate(clauses):
        asked = '?' in end or '？' in end or _QUESTION_END.search(clause) is not None
        value = _stated_value(form, clause)
        if value is not None:
            if asked:
                return None
            values.add(value)
        elif _stated_any(clause):
            if asked:
                return None
        elif _REMEMBER_ALONE.fullmatch(clause.strip()):
            if index + 1 >= len(clauses) or _stated_value(form, clauses[index + 1][0]) is None:
                return None
        elif _SMALL_TALK.fullmatch(clause.strip()):
            continue
        elif not _request(clause):
            return None
    return values or None


def supported_preference(entry, original):
    """Accept only a supported value stated in the original turn (whole-turn rule or mixed-turn rule, #2065)."""
    # Relaxing this rule (or `_FORMS` / `_statements` / `_value`) must change `lio_memory_gate` in the same PR: the
    # extraction gate skips a turn only because no form can match anywhere in it (`test_lio_memory_gate.Writable`).
    if sensitive(original) or sensitive(entry.text) or any(sensitive(evidence.quote) for evidence in entry.evidence):
        return False
    form = _FORMS.get(entry.slot)
    if entry.kind != 'preference' or form is None:
        return False
    value = _value(form, entry.text)
    if value is None or any(_value(form, evidence.quote) != value for evidence in entry.evidence):
        return False
    statements = _statements(original)
    values = {_value(form, statement) for statement in statements} - {None}
    if (values == {value}
            and all(any(_value(allowed, statement) is not None for allowed in _FORMS.values())
                    for statement in statements)):
        return True
    # #2065 mixed turn: every stated value of this slot agrees with the entry (its quotes were checked above).
    return _mixed_values(form, original) == {value}
