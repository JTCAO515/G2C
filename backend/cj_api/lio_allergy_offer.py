"""The allergy offer card a reply may carry (#3326, 旅客确认式, JT 12-18 option A).

Lio does not make the show-the-staff card. It offers to: this card names the foods of the nine the traveler seems to be
allergic to, as keys, and the App opens the allergy page with them ticked. The traveler removes and adds, and only the
traveler's tap makes the card for the staff, from the wording JT approved 2026-12-16 and the ticked names. So reading
here only chooses what is ticked at first; it does not have to be complete, and nothing it reads is ever shown.

Red line: no word of the traveler's and none of the model's goes on this card. `offer` takes only what `read` finds, and
what `read` finds is a subset of KEYS in KEYS order; the card has no other field.
"""
import re

from .lio_allergy_card import _ITEM_KEYS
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
# A clause that takes an allergy back outright: "I am not allergic any more", "没有任何过敏", "nobody here is allergic",
# "My peanut allergy is gone". It removes the foods it names, all of them when it names none.
_TAKEN_BACK = re.compile(
    r'不过敏|不再过敏|没(?:有)?(?:任何|什么)?(?:食物)?过敏|无(?:任何)?(?:食物)?过敏|不对[^，,。；;]{0,12}?过敏|不是[^，,。；;]{0,8}?过敏|过敏.{0,4}(?:好了|没了)|已经不过敏'
    r'|\b(?:not|never|no longer|isn[’\']t|aren[’\']t|don[’\']t|doesn[’\']t|do not|does not)\s+(?:\w+\s+){0,3}allerg'
    r'|\bno\s+(?:\w+\s+){0,2}allerg|\b(?:nobody|no one|none of us)\b|non-allergic|allergy[- ]free|outgrew|no longer have'
    r'|allerg\w*\s+(?:is|are|has|have|went|was)\s+(?:gone|away|cleared|over)|(?:i was|i\'m|i am) wrong', re.I)
# A clause that says a food is no trouble ("not tree nuts", "peanuts are fine now", "芝麻没事", "花生其实我可以吃"). Weaker than
# the above: it removes only what was said in earlier messages, never what the same message says is an allergy, and not from a
# question.
_CLEAR = re.compile(r'\bnot\b|\bno\b|\bexcept\b|\bother than\b|\bwithout\b|\bfine\b|\bokay\b|\bok\b|\bsafe\b|\bno problem'
                    r'|没事|没问题|不碍事|可以吃|能吃|不影响|除了', re.I)
_CLAUSES = re.compile(r'[^，,;；]+')
_BREAK = re.compile(r'\b(?:but|however|although)\b|但是?|不过(?!敏)|而是', re.I)
_ASKING = re.compile(r'[?？]|吗')
_SENTENCES = re.compile(r'[^.!?。！？;；\n]+[.!?。！？;；\n]*')


def _named(sentence):
    found = set()
    for word in _FIND.finditer(sentence):
        for pattern, keys in _EACH:
            if pattern.fullmatch(word.group()):
                found.update(keys)
                break
    return found


def _clauses(sentence):
    """The clauses of one sentence: split at commas and at "but"."""
    out = []
    for part in _CLAUSES.findall(sentence):
        out += [piece.strip() for piece in _BREAK.split(part) if piece and piece.strip()]
    return out


def read(texts):
    """`(keys, mentioned)` after the traveler's messages in order: the keys of the nine now said to be an allergy, and whether
    an allergy was brought up and not taken back at all. A reading may be short or long: the traveler ticks on the App's page."""
    keys, mentioned = set(), False
    for text in texts:
        for raw in _SENTENCES.findall(text):
            sentence = raw.strip()
            if not sentence:
                continue
            asked = bool(_ASKING.search(raw))
            positive, strong, weak = [], set(), set()
            for clause in _clauses(sentence):
                if _TAKEN_BACK.search(clause):
                    names = _named(clause)
                    strong |= names if names else set(KEYS)
                elif _CLEAR.search(clause) and not asked and _named(clause):
                    weak |= _named(clause)
                else:
                    positive.append(clause)
            joined = ', '.join(positive)
            added = _named(joined) if _TRIGGER.search(joined) else set()
            if added or _TRIGGER.search(joined):
                mentioned = True
            keys = (keys - strong - (weak - added)) | (added - strong)
    return keys, mentioned


def offer(request, state):
    """The offer for this turn, or None. Made when this message brings up an allergy (and does not only take one back), and
    either it is the first time in this stretch or it adds a food to what was said before: not on a repeat, not on a take-back,
    not on a removal."""
    before = [turn.text for turn in state.history if turn.role == 'traveler']
    prior, prior_mentioned = read(before)
    now, _ = read(before + [request.text])
    _, said_now = read([request.text])
    if not said_now:
        return None
    if prior_mentioned and not (now - prior):
        return None
    return OfferShow('allergy_offer', tuple(key for key in KEYS if key in now))
