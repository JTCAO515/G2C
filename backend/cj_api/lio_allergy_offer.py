"""The allergy offer card a reply may carry (#3326, 旅客确认式, JT 12-18 option A).

Lio does not make the show-the-staff card. It offers to: this card names the foods of the nine the traveler seems to be
allergic to, as keys, and the App opens the allergy page with them ticked. The traveler removes and adds, and only the
traveler's tap makes the card for the staff, from the wording JT approved 2026-12-16 and the ticked names. So reading
here only chooses what is ticked at first; it does not have to be complete, and nothing it reads is ever shown.

Red line: no word of the traveler's and none of the model's goes on this card. `offer` takes only what `read` finds, and
what `read` finds is a subset of KEYS in KEYS order; the card has no other field.
"""
import re

from .lio_allergy_card import _ALLERGY_WORD, _ITEM_KEYS, _SENTENCE
from .lio_harness.data import OfferShow

# The App's nine (LioFoodAllergen raw values), in the order the page lists them. They are the interface: never changed.
KEYS = ('peanut', 'treeNuts', 'shellfish', 'fish', 'egg', 'milk', 'wheat', 'soy', 'sesame')
# The recogniser's own keys (#3326 card) to the App's. Gluten and 麸质 are read as wheat there already.
_APP = {'allergy:peanut': 'peanut', 'allergy:tree_nut': 'treeNuts', 'allergy:shellfish': 'shellfish', 'allergy:fish': 'fish',
        'allergy:egg': 'egg', 'allergy:dairy': 'milk', 'allergy:wheat': 'wheat', 'allergy:soy': 'soy',
        'allergy:sesame': 'sesame'}
_EACH = tuple((re.compile('(?:' + words + ')', re.I), tuple(_APP[key] for key in keys)) for words, keys in _ITEM_KEYS)
# One whole word at a time, left to right (so shellfish is not also fish, peanuts not also nuts, eggplant not an egg).
_FIND = re.compile('(?<![a-z])(?:' + '|'.join(words for words, _ in _ITEM_KEYS) + ')(?![a-z])', re.I)
# A sentence that brings up an allergy at all. Narrower than the card's reading of reactions on purpose: this decides
# whether to offer, and an offer for "I threw up" would be noise.
_TRIGGER = re.compile(r'过敏|過敏|(?<![a-z])(?:allerg|anaphyla|epi-?pens?|coeliac|celiac)', re.I)
# A sentence that takes an allergy back: "I am not allergic any more", "没有任何过敏", "nobody here is allergic".
_TAKEN_BACK = re.compile(
    r'不过敏|不再过敏|没(?:有)?(?:任何|什么)?(?:食物)?过敏|无(?:任何)?(?:食物)?过敏|不对[^，,。；;]{0,12}?过敏|不是[^，,。；;]{0,8}?过敏|过敏.{0,4}(?:好了|没了)|已经不过敏'
    r'|\b(?:not|never|no longer|isn[’\']t|aren[’\']t|don[’\']t|doesn[’\']t)\s+(?:\w+\s+)?allerg'
    r'|\bno (?:food )?allerg|\b(?:nobody|no one|none of us)\b|non-allergic|allergy[- ]free|outgrew|no longer have', re.I)


def _named(sentence):
    found = set()
    for word in _FIND.finditer(sentence):
        for pattern, keys in _EACH:
            if pattern.fullmatch(word.group()):
                found.update(keys)
                break
    return found


# Where the part of a sentence that takes an allergy back ends: a comma, a stop, or "but".
_CLAUSE_END = re.compile(r'[，,。；;.!?]|\bbut\b|\bhowever\b|但是?|不过|而是', re.I)


def read(texts):
    """`(keys, mentioned, taken_back)` after the traveler's messages in order: the keys of the nine now said to be an
    allergy, whether an allergy was brought up at all, and whether the last thing said about it took one back."""
    keys, mentioned, taken_back = set(), False, False
    for text in texts:
        for sentence in (part.strip() for part in _SENTENCE.split(text)):
            if not sentence or not _TRIGGER.search(sentence):
                continue
            # Every part that takes an allergy back removes the foods it names (all of them when it names none) and is
            # left out of what remains, which is read as usual: "我不对花生过敏，对鸡蛋过敏" takes peanuts back and adds eggs.
            rest, at = [], 0
            for taken in _TAKEN_BACK.finditer(sentence):
                if taken.start() < at:
                    continue
                end = _CLAUSE_END.search(sentence, taken.end())
                stop = end.start() if end else len(sentence)
                named = _named(sentence[taken.start():stop])
                keys -= named if named else set(KEYS)
                taken_back = True
                rest.append(sentence[at:taken.start()])
                at = stop
            rest.append(sentence[at:])
            remainder = ' '.join(rest)
            if _TRIGGER.search(remainder):
                keys |= _named(remainder)
                mentioned, taken_back = True, False
    return keys, mentioned, taken_back


def offer(request, state):
    """The offer for this turn, or None. Made when this message brings up an allergy and either it is the first time in
    this stretch or it adds a food to what was said before: not when it repeats, takes one back or removes one."""
    before = [turn.text for turn in state.history if turn.role == 'traveler']
    prior, prior_mentioned, _ = read(before)
    now, mentioned, taken_back = read(before + [request.text])
    said_now = read([request.text])
    if not said_now[1] or said_now[2] and not _adds(request.text):
        return None
    if prior_mentioned and not (now - prior):
        return None
    return OfferShow('allergy_offer', tuple(key for key in KEYS if key in now))


def _adds(text):
    """Whether any sentence of the message brings up an allergy without taking it back."""
    return any(_TRIGGER.search(part) and not _TAKEN_BACK.search(part) for part in _SENTENCE.split(text))
