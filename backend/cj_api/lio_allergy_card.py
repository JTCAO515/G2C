"""The allergy card a reply may carry (#3326): an `ask` card the traveler shows to restaurant staff.

Both sentences are fixed (wording approved by JT, 2026-12-16) and only the allergens are filled in, by code, from the nine
it can name, read from the traveler's messages in this conversation. Nothing the model wrote and none of the traveler's words go on it. The
recognisers live here because cj_api.lio_harness holds no regular expressions.
"""
from functools import lru_cache
import json
from pathlib import Path
import re

from .lio_harness.data import ShowCard
from .lio_safety_constraints import normalize_safety_forms

_ALLERGY_LEXICON_PATH = Path(__file__).with_name('lio_allergy_lexicon.v1.json')
_I18N_CARD_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')


_SHARED_ZH_EN_COGNATES = frozenset((
    r'\bsesame\b', r'\bgluten\b', r'\btofu\b', r'\bsoya\b', r'\btahini\b',
    '蟹', '卵', '大豆', '小麦', '牛乳', '乳製品', '貝類', '貝(?![塚島])', '魚(?!座|沼)', '魚類',
    '海老', '玉子', '胡麻', '胡桃', '鶏卵', '甲殻類', '牡蠣',
))


@lru_cache(maxsize=1)
def _i18n_card_blockers():
    """Compile 5-locale allergy/reaction triggers so card() fails closed on unread foreign-language allergies.

    Avoid patterns identical to English/Chinese closed-form words already read by _ITEM_KEYS/_ALLERGY_WORD so valid
    zh/en closed-form allergy conversations continue to build cards normally.
    """
    raw = json.loads(_ALLERGY_LEXICON_PATH.read_text(encoding='utf-8'))
    patterns = [
        r'\ballergie\b', r'\ballergique\b', r'\bcoeliaque\b', r'\bceliaque\b',
        r'\banaphylaxie\b', r'\bchoc anaphylactique\b',
    ]
    for locale in ('es', 'ja', 'ru', 'ko', 'de'):
        for group in ('triggers', 'reactions'):
            for pat in raw.get(group, {}).get(locale, ()):
                if locale in ('es', 'de') and pat in (r'\bepi-?pens?\b', r'\bintoleran\w*', r'\banaphylax\w*'):
                    continue
                patterns.append(pat)
    for pat in raw.get('reactions', {}).get('fr', ()):
        patterns.append(pat)
    for locale in _I18N_CARD_LOCALES:
        for by_loc in raw.get('allergens', {}).values():
            for pat in by_loc.get(locale, ()):
                if pat in _SHARED_ZH_EN_COGNATES:
                    continue
                patterns.append(pat)
    return tuple(re.compile(p) for p in patterns)


def _has_i18n_allergy_blocker(text):
    _, folded = normalize_safety_forms(text)
    if folded.isascii() and not any(w in folded for w in ('allergie', 'allergique', 'allergisch', 'coeliaque', 'celiaque', 'zoliakie', 'anaphylaxie', 'oedeme', 'urticaire', 'alerg', 'anafil', 'arachid', 'cacahu', 'noix', 'crustac', 'crevett', 'poisson', 'oeuf', 'lait', 'soja', 'mani', 'marisc', 'pescad', 'huevo', 'leche', 'trigo', 'sesamo', 'camaron', 'beurre', 'queso', 'celiac', 'epi-pen', 'erdnuss', 'schalentiere', 'meeresfruchte', 'milch', 'weizen', 'sesamol', 'fisch', 'nuss', 'schwellung', 'atemnot')):
        return False
    return any(pat.search(folded) for pat in _i18n_card_blockers())

ZH = '我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。'
EN = ("Someone at our table is allergic to {}. Please leave it out, including in seasonings, sauces and stock, and please "
      "don't cook our food in a shared wok or shared oil. If you're not sure, please tell us.")
# A traveler who writes Chinese reads the sentence itself; the line under it only says what the card is for.
GLOSS_ZH = '把这张卡给工作人员或身边的人看。'
# In the order the card names them; the words are the App's (LioDietaryNeed).
ALLERGENS = (
    ('allergy:peanut', '花生', 'peanuts'), ('allergy:tree_nut', '坚果', 'tree nuts'),
    ('allergy:shellfish', '虾蟹贝类', 'shellfish'), ('allergy:fish', '鱼', 'fish'), ('allergy:egg', '鸡蛋', 'eggs'),
    ('allergy:dairy', '乳制品', 'dairy'), ('allergy:wheat', '麸质', 'gluten'), ('allergy:soy', '大豆', 'soy'),
    ('allergy:sesame', '芝麻', 'sesame'),
)
_EATING = re.compile(r'吃|餐|饭|菜|火锅|厨|小吃|夜宵|店员|服务员|面馆'
                     r'|\b(?:eat\w*|food|restaurants?|dinner|lunch|breakfast|meals?|order\w*|menu|dish(?:es)?|hotpot|hot pot'
                     r'|snacks?|kitchen|chef|waiters?|servers?|spicy|noodles?)\b', re.I)
# A card names allergens as if they were the whole list, so it is made only when every mention of an allergy in the
# conversation reads as a closed list of words below. Anything else (squid, mango, "eggs too", "allergic to: ...") and
# there is no card: no card is always safer than a card with one allergen missing.
_ITEM_KEYS = (
    (r'花生|peanuts?', ('allergy:peanut',)),
    # Bare "nuts" / 坚果 names both: kitchen staff in China often do not count a peanut as a nut.
    (r'坚果|nuts?', ('allergy:peanut', 'allergy:tree_nut')),
    (r'核桃|腰果|杏仁|tree nuts?|walnuts?|cashews?|almonds?', ('allergy:tree_nut',)),
    (r'虾蟹贝类|虾蟹|螃蟹|贝类|虾|蟹|shellfish|shrimps?|prawns?|crabs?', ('allergy:shellfish',)),
    (r'海鲜|seafood', ('allergy:shellfish', 'allergy:fish')),
    (r'鱼类|鱼|fish', ('allergy:fish',)),
    (r'鸡蛋|蛋类|蛋|eggs?', ('allergy:egg',)),
    (r'牛奶|乳制品|奶制品|dairy|milk', ('allergy:dairy',)),
    (r'麸质|小麦|gluten|wheat', ('allergy:wheat',)),
    (r'大豆|黄豆|soya?', ('allergy:soy',)),
    (r'芝麻|sesame', ('allergy:sesame',)),
)
_ITEM = '(?:' + '|'.join(words for words, _ in _ITEM_KEYS) + ')'
_EACH = tuple((re.compile('(?:' + words + ')', re.I), keys) for words, keys in _ITEM_KEYS)
_WORD = re.compile(_ITEM, re.I)
_EN_LIST = _ITEM + r'(?:(?:\s*,\s*(?:and\s+)?|\s+(?:and|&)\s+)' + _ITEM + r')*'
_ZH_LIST = _ITEM + r'(?:(?:、|和|跟|与|及)' + _ITEM + r')*'
_EN_AFTER = (r"(?:\s*$|\s*,\s*(?:(?:please )?keep that in mind(?: for tonight)?"
             r"|(?:where|what) (?:can|should|do) we (?:eat|order|have)(?: (?:for )?(?:dinner|lunch|breakfast|tonight))?)\s*$)")
_ZH_AFTER = r'(?:\s*$|\s*[，,]\s*(?:晚饭|午饭|早饭|今晚|中午)?(?:吃什么|去哪吃|去哪里吃)(?:好|呢)?\s*$)'
_EN_WHO = r"(?:i am|i[’']m|we are|we[’']re|he is|she is|he[’']s|she[’']s|(?:my )?[a-z]+ is)\s+(?:also\s+)?(?:severely\s+)?"
_ZH_WHO = r'(?:我|我们|我朋友|朋友|孩子|我孩子|我儿子|我女儿|我老婆|我老公|他|她)?'
_STRICT = tuple(re.compile(form, re.I) for form in (
    r'^(?:also,?\s+)?' + _EN_WHO + r'allergic to (?P<list>' + _EN_LIST + r')' + _EN_AFTER,
    r'^(?:(?:i|we|he|she|my [a-z]+)\s+(?:also\s+)?(?:has|have)\s+)?(?:an?\s+)?(?:severe\s+|bad\s+)?(?P<list>' + _EN_LIST
    + r')\s+allerg(?:y|ies)' + _EN_AFTER,
    r'^(?:对了\s*[，,]\s*|另外\s*[，,]\s*)?' + _ZH_WHO + r'(?:也)?对(?P<list>' + _ZH_LIST + r')(?:都)?(?:严重)?过敏' + _ZH_AFTER,
    r'^' + _ZH_WHO + r'(?P<list>' + _ZH_LIST + r')(?:严重)?过敏' + _ZH_AFTER,
))
# Words that say something is not to be eaten, the word "allergy" or not. A sentence with one must be a closed form.
# Chinese characters next to an English reaction must not hide it from the card.
_ALLERGY_WORD = re.compile(
    r'过敏|過敏|乳糖不耐|不耐受|肿|腫|休克|疹|痒|吐|拉肚子|不舒服|呼吸'
    r'|(?<![a-z])(?:allerg|anaphyla|coeliac|celiac|intoleran|react\w*|swell\w*|swollen|'
    r'(?<!(?<![a-z])bee[ -])hives|rash(?![ -]guards?(?![a-z]))|epi-?pens?(?![a-z])|'
    r'itch\w*|sick|vomit\w*|throw(?:s|ing)? up)', re.I)
_AND_MORE = re.compile(r"也是|还有|也不能|也不行|也一样|吃不了|不能吃|不能碰|别放|不放|不要|以及"
                       r"|\b(?:no|too|as well|also|either|plus|without|avoid\w*|can[’']?t (?:eat|have)|cannot (?:eat|have))\b", re.I)
# In a conversation that brings up an allergy, before or after, every other sentence must plainly be about something
# else: a question, a thank-you or a complete statement about walking or museums.
# "Mango." or "Yes, eggs." after "anything else?" is one more allergen.
_ELSEWHERE = re.compile(r"^(?:and\s+)?(?:where|what|which|how|is|are|can we|could we|any|do you|does)\b|^(?:thanks?|thank you)$"
                        r"|^I (?:like|enjoy|prefer) (?:(?:long |short )?walks|museums)$"
                        r"|^(?:那)?(?:晚饭|午饭|早饭|今晚|中午|去哪|哪|怎么|什么|有什么|有没有|推荐)|^谢谢你?$", re.I)
# Review P1 (#3360): a sentence let through as "about something else", and the summary of earlier segments, must not
# bear on who may not eat what. Anything below stops the card; it never adds a word to it. Wider than the nine the card
# can name on purpose: more foods, other people, and what a reaction sounds like. Stopping too often costs a card,
# never a missing allergen.
# What a serious reaction sounds like, whatever the food. One of these anywhere in what the traveler said, or in the
# summary of earlier segments, and there is no card: the card does not try to tell which allergen the reaction belongs to.
_SEVERE = re.compile(
    r'医院|急诊|急救|抢救|救护车|喘|窒息|憋气|喉咙|嗓子|舌头|嘴麻|舌麻|发麻|麻木|发紧|进院|送医|休克|昏|晕倒|倒下|肿|腫'
    r'|(?<![a-z])(?:hospital\w*|er|emergency|ambulance|paramedics?|breath\w*|throat|tongue|chok\w*|tingl\w*|numb\w*|'
    r'faint\w*|collaps\w*|anaphyla\w*|epi-?pens?|adrenaline|auto-?injector|swell\w*|swollen|wheez\w*|gasp\w*)(?![a-z])', re.I)
_BEARS_ON_IT = re.compile(
    # people other than "we"
    r'老婆|老公|妻子|丈夫|孩子|小孩|儿子|女儿|宝宝|宝贝|朋友|同事|父母|爸爸|妈妈|家人|他们|他|她'
    r'|过激|反应'
    # foods that belong to the nine, by other names
    r'|生蚝|蚝|蛎|蛤|蚌|扇贝|贻贝|淡菜|龙虾|小龙虾|鲍鱼|鲍|螺|鱿鱼|章鱼|墨鱼|乌贼|海参|蟹黄|虾仁|鱼子|鱼籽|三文鱼|金枪鱼|鳕鱼'
    r'|榛子|开心果|碧根果|夏威夷果|松子|栗子|腰果|花生酱|芝麻酱|豆浆|豆腐|酱油|奶酪|芝士|酸奶|黄油|奶油|面粉|面包|蛋糕'
    r'|(?<![a-z])(?:wife|husband|son|daughter|kids?|child|children|baby|friends?|colleagues?|mom|dad|mother|father|partner'
    r'|girlfriend|boyfriend|he|she|his|her|him|they|their|dizzy|trouble|reaction|'
    r'oysters?|clams?|mussels?|scallops?|lobsters?|crawfish|crayfish|squid|octopus|abalone|calamari|salmon|tuna|cod|anchov\w*|'
    r'sardines?|roe|hazelnuts?|pistachios?|pecans?|macadamia|pine nuts?|chestnuts?|cheese|yogh?urt|butter|cream|whey|casein|'
    r'bread|flour|cake|tofu|soy sauce|miso|tahini|peanut butter)(?![a-z])', re.I)
# Review P1 (#3360, second round): a list of what to stop on is never complete (langoustines, mayo, edamame, 蚬, 腐竹,
# "pass out", "起包", a sister, a grandmother, Spanish...). In a conversation that brings up an allergy, a sentence that
# is not itself one of the closed forms is let through only when every word of it is an everyday word of asking where to
# eat or go, below. Any other word and there is no card. This costs cards, never an allergen.
_PLAIN_EN = frozenset("""
    where what which how when who is are was be do does have can could should would will we i you it the a an to for in at of on and or
    with near nearby around from by about this that these those there here my our us me any some something anything good best
    nice great cheap quiet local famous popular open late early now today tonight tomorrow morning evening afternoon dinner
    lunch breakfast brunch supper meal meals food dish dishes eat eating order menu restaurant restaurants place places spot
    spots street area city town district go going get getting see visit buy find recommend recommendation recommendations
    suggest suggestions like love enjoy prefer want need thanks thank please also ok okay fine far long short walk walks walking
    museum museums park metro subway station bus taxi train hotel number one two three four five six seven eight nine ten first
    second after before distance minute minutes hour hours archives trash bin bins rash guard guards bee hives spicy sichuan
    cantonese chengdu beijing shanghai xi'an chongqing guangzhou shenzhen hangzhou bund yuyuan forbidden palace great wall
    """.split())
_PLAIN_ZH = re.compile(
    '怎么走|怎么去|有没有|好吃的|可不可以|能不能|晚饭|午饭|早饭|夜宵|宵夜|早餐|午餐|晚餐|今晚|今天|明天|中午|早上|晚上|附近|周围|'
    '哪里|哪儿|怎么|什么|推荐|好吃|好的|我们|你们|是否|比较|多远|多久|分钟|小时|路线|地铁|公交|打车|博物馆|长城|外滩|故宫|豫园|'
    '喜欢|景点|餐厅|饭店|饭馆|小吃|火锅|川菜|粤菜|地方|谢谢|麻烦|请问|一下|一起|[哪有好的吗呢吧啊了个家去走到在从和跟与及我你想要可能是很最离远近站店吃看逛玩买请后前]')
_PLAIN_NOISE = re.compile(r'[\s\d，,。.、？?！!；;：:\-—"“”\'’（）()]')
_PLAIN_WORD = re.compile(r"[a-z]+(?:['’][a-z]+)?")


def _plain(sentence):
    """Whether every word of the sentence is an everyday word of asking where to eat or go (review P1-A)."""
    low = sentence.lower()
    if any(word not in _PLAIN_EN for word in _PLAIN_WORD.findall(low)):
        return False
    return _PLAIN_NOISE.sub('', _PLAIN_ZH.sub('', _PLAIN_WORD.sub('', low))) == ''


_SENTENCE = re.compile(r'[.!?。！？;；\n]+')


def _named_in(text):
    """The keys this message of a conversation about an allergy names, or None when it says something that is not one
    of the closed forms and could bear on them. An empty set: it is plainly about something else."""
    found = set()
    for sentence in (part.strip() for part in _SENTENCE.split(text)):
        if not sentence:
            continue
        if not _ALLERGY_WORD.search(sentence):
            if _AND_MORE.search(sentence):
                return None
            if (_WORD.search(sentence) or _BEARS_ON_IT.search(sentence) or not _ELSEWHERE.match(sentence)
                    or not _plain(sentence)):
                return None
            continue
        match = next((m for m in (form.match(sentence) for form in _STRICT) if m), None)
        if match is None or len(_ALLERGY_WORD.findall(sentence)) != 1:
            return None
        for word in _WORD.finditer(match.group('list')):
            for pattern, keys in _EACH:
                if pattern.fullmatch(word.group()):
                    found.update(keys)
                    break
    return found


def _about_eating(texts):
    return any(_EATING.search(text) for text in texts[-2:])


def card(request, state):
    """The card for this turn, or None: no allergen it can name, anything about allergies it cannot read in full, not
    about eating, or an earlier message of the conversation already brought up the same allergens over food."""
    # The host gives the model saved items separately. This card cannot read them or the file's safety
    # entries, so it could leave an allergen out. Only 'given' means items were passed on this turn.
    # Only a Memory confirmed to hold nothing lets a card name the allergens of this conversation as the whole list: items
    # handed to the model ('given'), kept from it (filtered or 'withheld'), or a host that does not say what Memory is (state
    # '') may hold another allergen the card cannot see. 'not_granted' counts as nothing only because the host read the RUN's
    # whole canonical snapshot, which does not depend on consent, and found no item on file (`memory_filtered` is False then);
    # consent alone proves nothing, a withdrawn account keeps what it saved. Where the list cannot be confirmed whole there
    # is no card.
    # The conversation the card reads is whole only if the host could read it: a stretch whose history was held back (a
    # mask that cannot be decided) shows the card one message and nothing before it (review P1-1, round 2).
    if state.stretch is not None and state.stretch.withheld:
        return None
    if (state.memory not in ('empty', 'not_granted') or state.memory_filtered
            or any(entry.safety for entry in state.traveler.entries)):
        return None
    # Earlier quotes reach the model but are truncated. Do not infer a complete list from them.
    # The same holds for the summary, which is read like a sentence of the conversation: a food of the nine, or anyone
    # or anything that bears on it, and there is no card (review P1-1).
    if (_ALLERGY_WORD.search(state.earlier) or _AND_MORE.search(state.earlier) or _WORD.search(state.earlier)
            or _BEARS_ON_IT.search(state.earlier)
            or not all(_plain(part.strip()) for part in _SENTENCE.split(state.earlier) if part.strip())):
        return None
    said = [turn.text for turn in state.history if turn.role == 'traveler'] + [request.text]
    # A serious reaction in the conversation or the summary, with no way to say which allergen it belongs to: no card.
    if any(_SEVERE.search(text) for text in (*said, state.earlier)):
        return None
    # Fail closed if a non-zh/en allergy/reaction word appears (cannot guarantee closed list completeness).
    if any(_has_i18n_allergy_blocker(text) for text in (*said, state.earlier)):
        return None
    if not any(_ALLERGY_WORD.search(text) for text in said):
        return None
    told, so_far = set(), []
    for text in said:
        found = _named_in(text)
        if found is None:
            return None
        told |= found
        so_far.append(frozenset(told))
    if not told or not _about_eating(said):
        return None
    # An active safety profile may withhold a partial card, never supply words for one.
    if state.safety_profile is not None and any(
            key.startswith('allergy:') and key not in told for key in state.safety_profile.keys):
        return None
    for index, keys in enumerate(so_far[:-1]):
        if keys == told and _about_eating(said[:index + 1]):
            return None
    named = tuple(row for row in ALLERGENS if row[0] in told)
    zh = ZH.format('、'.join(row[1] for row in named))
    gloss = GLOSS_ZH if request.locale == 'zh' else EN.format(' and '.join(row[2] for row in named))
    return ShowCard('ask', zh, gloss)
