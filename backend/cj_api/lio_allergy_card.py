"""The allergy card a reply may carry (#3326): an `ask` card the traveler shows to restaurant staff.

Both sentences are fixed (wording approved by JT, 2026-12-16) and only the allergens are filled in, by code, from the nine
it can name, read from the traveler's messages in this conversation. Nothing the model wrote and none of the traveler's words go on it. The
recognisers live here because cj_api.lio_harness holds no regular expressions.
"""
import re

from .lio_harness.data import ShowCard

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
    (r'坚果|核桃|腰果|杏仁|(?:tree )?nuts?|walnuts?|cashews?|almonds?', ('allergy:tree_nut',)),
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
_EN_AFTER = r'(?:\s*$|\s*,\s*(?:so|keep|please|where|what|which|can|could|how|any)\b)'
_ZH_AFTER = r'(?:\s*$|\s*[，,]\s*(?:晚饭|午饭|早饭|今晚|中午|想|请|去|在|怎么|哪|能|可以|有什么|推荐|帮))'
_STRICT = tuple(re.compile(form, re.I) for form in (
    r"^[^,，、:：]*?(?:对了\s*[,，]\s*)?[^,，、:：]*?\ballergic to (?P<list>" + _EN_LIST + r')' + _EN_AFTER,
    r"^(?:[\w’' ]*\b(?:has|have|got|with)\s+)?(?:an?\s+)?(?:severe\s+|bad\s+)?(?P<list>" + _EN_LIST + r')\s+allerg(?:y|ies)' + _EN_AFTER,
    r'^(?:对了[，,]|另外[，,])?[^，,、:：对]{0,8}对(?P<list>' + _ZH_LIST + r')(?:都)?(?:严重)?过敏' + _ZH_AFTER,
    r'^(?:我|我们|我朋友|朋友|孩子|我孩子|我儿子|我女儿|他|她)?(?P<list>' + _ZH_LIST + r')(?:严重)?过敏' + _ZH_AFTER,
))
_ALLERGY_WORD = re.compile(r'过敏|\ballerg|\banaphyla', re.I)
# Something added to what was said before, or one more thing that cannot be eaten, without the word "allergy".
_AND_MORE = re.compile(r"也是|还有|也不能|也不行|也一样|吃不了|不能吃|不能碰"
                       r"|\b(?:too|as well|also|either|plus|can[’']?t (?:eat|have)|cannot (?:eat|have))\b", re.I)
_SENTENCE = re.compile(r'[.!?。！？;；\n]+')


def _named_in(text):
    """The keys this message names as allergies, or None when it says something about allergies that is not one of the
    closed forms. An empty set: it says nothing about them."""
    found = set()
    for sentence in _SENTENCE.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if not _ALLERGY_WORD.search(sentence):
            if _AND_MORE.search(sentence):
                return None
            continue
        match = next((m for m in (form.match(sentence) for form in _STRICT) if m), None)
        if match is None:
            return None
        outside = sentence[:match.start('list')] + sentence[match.end('list'):]
        if _WORD.search(outside) or len(_ALLERGY_WORD.findall(sentence)) != 1:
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
    said = [turn.text for turn in state.history if turn.role == 'traveler'] + [request.text]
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
    for index, keys in enumerate(so_far[:-1]):
        if keys == told and _about_eating(said[:index + 1]):
            return None
    named = tuple(row for row in ALLERGENS if row[0] in told)
    zh = ZH.format('、'.join(row[1] for row in named))
    gloss = GLOSS_ZH if request.locale == 'zh' else EN.format(' and '.join(row[2] for row in named))
    return ShowCard('ask', zh, gloss)
