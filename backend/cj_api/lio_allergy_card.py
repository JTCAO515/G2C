"""The allergy card a reply may carry (#3326): an `ask` card the traveler shows to restaurant staff.

Both sentences are fixed (wording approved by JT, 2026-12-16) and only the allergens are filled in, by code, from the nine
the conversation's safety profile can name. Nothing the model wrote and none of the traveler's words go on it. The
recognisers live here because cj_api.lio_harness holds no regular expressions.
"""
import re

from .lio_harness.data import ShowCard
from .lio_harness.safety_profile import profile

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
# Allergens a traveler may name that the nine do not cover. A card that left one out would read as the whole list, so a
# conversation that names one gets no card at all.
_NOT_ON_THE_LIST = re.compile(
    r'芒果|荞麦|芹菜|芥末|羽扇豆|亚硫酸|味精|猕猴桃|奇异果|蘑菇|菌|大蒜|洋葱|香菜|桃|菠萝|草莓|番茄|西红柿|玉米|椰|牛肉|羊肉|鸡肉|猪肉|蜂'
    r'|\b(?:mango\w*|buckwheat|celery|mustard|lupin\w*|sul(?:ph|f)ites?|msg|kiwi\w*|mushrooms?|garlic|onions?|cilantro|coriander'
    r'|peach\w*|pineapples?|strawberr\w*|tomato\w*|corn|coconuts?|beef|lamb|chicken|pork|honey)\b', re.I)
_ALLERGY_WORD = re.compile(r'过敏|\ballerg|\banaphyla', re.I)


def _keys(text, history, entries):
    found = set(profile(text, history, entries).keys)
    return tuple(row for row in ALLERGENS if row[0] in found)


def _about_eating(texts):
    return any(_EATING.search(text) for text in texts[-2:])


def card(request, state):
    """The card for this turn, or None: no allergen it can name, one it cannot, not about eating, or an earlier message
    of the conversation already brought up the same allergens over food (the card was offered then)."""
    history = tuple(state.history)
    entries = state.traveler.entries
    named = _keys(request.text, history, entries)
    if not named:
        return None
    said = [turn.text for turn in history if turn.role == 'traveler'] + [request.text]
    if any(_ALLERGY_WORD.search(text) and _NOT_ON_THE_LIST.search(text) for text in said):
        return None
    if not _about_eating(said):
        return None
    index = 0
    for position, turn in enumerate(history):
        if turn.role != 'traveler':
            continue
        index += 1
        if _about_eating(said[:index]) and _keys(turn.text, history[:position], entries) == named:
            return None
    zh = ZH.format('、'.join(row[1] for row in named))
    gloss = GLOSS_ZH if request.locale == 'zh' else EN.format(' and '.join(row[2] for row in named))
    return ShowCard('ask', zh, gloss)
