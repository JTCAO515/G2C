"""The allergy offer card a reply may carry (#3326, 旅客确认式, JT 12-18 option A).

Lio does not make the show-the-staff card. It offers to: this card names the foods of the nine the traveler seems to be
allergic to, as keys, and the App opens the allergy page with them ticked. The traveler removes and adds, and only the
traveler's tap makes the card for the staff, from the wording JT approved 2026-12-16 and the ticked names. So reading
for preselection need not be complete. Answer safety separately tracks what the traveler has not clearly withdrawn.

Red line: no word of the traveler's and none of the model's goes on this card. `offer` takes only what `read` finds, and
what `read` finds is a subset of KEYS in KEYS order; the card has no other field.
"""
import re

from .lio_allergy_card import _ITEM, _ITEM_KEYS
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
# "My peanut allergy is gone", "花生我已经脱敏了". It removes the foods it names, all of them when it names none.
_TAKEN_BACK = re.compile(
    r'不过敏|不再过敏|没(?:有)?(?:任何|什么)?(?:食物)?过敏|无(?:任何)?(?:食物)?过敏|不对[^，,。；;]{0,12}?过敏|不是[^，,。；;]{0,8}?过敏|过敏.{0,4}(?:好了|没了)|已经不过敏'
    r'|脱敏|过敏.{0,6}(?:消失|痊愈|好了)'
    r'|\b(?:not|never|no longer|isn[’\']t|aren[’\']t|don[’\']t|doesn[’\']t|do not|does not)\s+(?:\w+\s+){0,3}allerg'
    r'|\bno\s+(?!(?:other|more|further|additional)\b)(?:\w+\s+){0,2}allerg|\b(?:nobody|no one|none of us)\b|non-allergic|allergy[- ]free|outgrew|outgrown|no longer have'
    r'|allerg\w*\s+(?:is|are|has|have|went|was)\s+(?:gone|away|cleared|over)|\b(?:i[’\']m|i am|got|get|am|is|are) over (?:my|the|his|her)\s+(?:\w+\s+){0,2}allerg'
    r'|cleared me for\b|(?:don|doesn)[’\']t bother', re.I)
# These three only take a food back when they name one: "it doesn't bother me, but I'm allergic to peanuts" is no retraction.
_NEEDS_FOOD = re.compile(r'脱敏|cleared me|(?:don|doesn)[’\']t bother', re.I)
# A clause that says a food is no trouble ("peanuts are fine now", "芝麻没事", "花生其实我可以吃", "I can eat peanuts now"), or
# that takes one named food out of what was just said ("..., not tree nuts", "过敏的是花生，不是鸡蛋"). Weaker than the above:
# it removes only what was said in earlier messages, never what the same message says is an allergy, never from a question,
# and never from a clause that itself brings up an allergy. "no peanuts please" and "不能吃花生" are requests, not retractions.
_NEGATING = re.compile(r"\b(?:not|no|never|without)\b|n[’']t\b|不|没(?!事|问题)|别|无", re.I)
_FINE = re.compile(r"\b(?:fine|ok|okay|safe)\b|\bno problem\b|\bnot a problem\b|\bcan eat\b.*\bnow\b|\bcan now (?:eat|have)\b|\bbother\b|(?<![不别没])(?:可以|能)吃|没事|没问题|不碍事|不影响", re.I)
_NOT_FOOD = re.compile(r"^\s*(?:(?:but|and)\s+)?not\b|^\s*不是", re.I)
_CLAUSES = re.compile(r'[^，,;；]+')
_BREAK = re.compile(r'\b(?:but|however|although)\b|但是?|不过(?!敏)|而是|(?=不是)|(?=\bnot\b(?!\s+a problem))', re.I)
_ASKING = re.compile(r'[?？]|吗')
_SENTENCES = re.compile(r'[^.!?。！？;；\n]+[.!?。！？;；\n]*')
# The traditional characters of the words above and of the foods, so 對花生不過敏 reads like 对花生不过敏.
_SIMPLE = str.maketrans('過對沒問題說錯現經後還點會體鮮這個們來嗎無癒脫蝦貝類魚雞麥麩質黃堅製乳礙響', '过对没问题说错现经后还点会体鲜这个们来吗无愈脱虾贝类鱼鸡麦麸质黄坚制乳碍响')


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


def _clears(clause):
    """Whether a clause without an allergy in it says a food is no trouble or takes one out of what was just said."""
    if _NOT_FOOD.match(clause):
        return True
    # What says "fine" may itself hold a negation ("no problem", "not a problem", "不影响"): take it out before looking.
    return bool(_FINE.search(clause)) and not _NEGATING.search(_FINE.sub(' ', clause))


def read(texts):
    """Current preselection and first-mention history for the App's nine keys only."""
    keys, mentioned = set(), False
    for text in texts:
        for raw in _SENTENCES.findall(text.translate(_SIMPLE)):
            sentence = raw.strip()
            if not sentence:
                continue
            asked = bool(_ASKING.search(raw))
            positive, strong, weak = [], set(), set()
            for clause in _clauses(sentence):
                names = _named(clause)
                if _TAKEN_BACK.search(clause) and (names or not _NEEDS_FOOD.search(clause)):
                    strong |= names if names else set(KEYS)
                elif not _TRIGGER.search(clause) and not asked and names and _clears(clause):
                    weak |= names
                else:
                    positive.append(clause)
            joined = ', '.join(positive)
            says_allergy = bool(_TRIGGER.search(joined))
            added = _named(joined) if says_allergy else set()
            mentioned |= says_allergy
            keys = (keys - strong - (weak - added)) | (added - strong)
    return keys, mentioned


# Preselection can forget a whole category. The safety rewrites must instead account for each statement
# in this stretch. Match only direct first-person statements, before _clauses can separate "not" from its
# subject. No inference about who "my friend", "we" or a pronoun refers to.
_SELF_ZH = r'我(?:现在)?(?:已经)?'
_SELF_EN = r"i(?: am|['’]m) "
_CORRECTION = re.compile(r'^(?:actually[, ]+|其[实實][，, ]*)')
# Only a complete list of food names makes a statement eligible for personal retraction. The words of
# the nine stay distinct (shrimp and crab), as do plain fruit names outside the nine. Unknown words,
# comparisons and extra subjects leave the statement protected. This grammar never adds preselection keys.
_FOOD = (rf'(?:{_ITEM}|kiwis?|lychees?|mango(?:es)?|coconuts?|dragon fruit|passion fruit|papaya'
         r'|奇[異异]果|[獼猕]猴桃|荔枝|芒果|椰子|火[龍龙]果|百香果|木瓜)')
_LIST_BREAK = re.compile(r'(?: ?[,，、](?: (?:and|or))? ?| (?:and|or) | ?[&和与與及跟] ?)')
_FOODS = rf'({_FOOD}(?:{_LIST_BREAK.pattern}{_FOOD})*)'
_HAVE = rf'(?:an? )?(?:allergy to {_FOODS}|{_FOODS} allergy)'
_STATED = re.compile(
    rf'{_SELF_ZH}(?:也)?对{_FOODS}(?:都)?(?:严重)?过敏了?'
    rf'|{_SELF_EN}(?:(?:also|severely) )?allergic to {_FOODS}'
    rf'|i have {_HAVE}')
_RETRACTED = re.compile(
    rf'{_SELF_ZH}(?:对{_FOODS}(?:都)?(?:已经)?不再?|不再?对{_FOODS})过敏了?'
    rf'|{_SELF_EN}(?:not|no longer) allergic to {_FOODS}(?: any ?more| now)?'
    rf"|i (?:don['’]t|do not|no longer) have {_HAVE}")
_ALL_CLEAR = re.compile(
    _SELF_ZH + r'(?:不再?|没(?:有)?|无)(?:任何|什么)?(?:食物|食品)?过敏了?'
    r'|' + _SELF_EN + r'(?:no longer allergic|not allergic any ?more)'
    r"|i (?:(?:don['’]t|do not|no longer) have(?: any)?|have no) (?:food )?allergies(?: any ?more)?")
_MEAL_QUESTION = re.compile(r'(?:(?:what|where) (?:can|could|should) i (?:order|eat)|我?(?:能|可以|应该)吃什[么麼])[?？]+')
_REFERENCE = re.compile(r'[它他她这那其]|\b(?:it|them|this|that|these|those|either|both)\b')


def _objects(match):
    """Literal objects for this comparison only, never fields of a card, profile, or trace."""
    words = next(group for group in match.groups() if group)
    return set(_LIST_BREAK.split(words))


def _statements(text):
    """Allow a separate food question after a statement. Keep every other qualifier and subject intact."""
    for raw in _SENTENCES.findall(text.translate(_SIMPLE)):
        sentence = ' '.join(raw.casefold().split()).rstrip('.!！。;；')
        if not sentence:
            continue
        if _ASKING.search(raw):
            head, _, question = sentence.replace('，', ',').rpartition(',')
            # A mere mention of eating in a trailing clause can hide another person's constraint.
            if _MEAL_QUESTION.fullmatch(question.strip()):
                if not head:
                    continue
                sentence = head.strip()
        yield _CORRECTION.sub('', sentence)


def _updated(active, text, positive):
    """Apply only fully accounted-for messages. None means the scope is uncertain, not an empty set."""
    pending = active.copy()
    for sentence in _statements(text):
        # Keep a denial from consuming a second declaration. Even another sentence without an allergy
        # word may change the subject or cast doubt on a correction ("My friend still is.", "Or am I?").
        if _ASKING.search(sentence) or len(_TRIGGER.findall(sentence)) != 1:
            return None
        if _ALL_CLEAR.fullmatch(sentence):
            pending.clear()
        elif match := _RETRACTED.fullmatch(sentence):
            targets = _objects(match)
            if not targets or not targets <= pending or _REFERENCE.search(sentence):
                return None
            pending -= targets
        elif positive and (match := _STATED.fullmatch(sentence)):
            targets = _objects(match)
            if not targets:
                return None
            pending.update(targets)
        else:
            return None
    return pending


def active_allergy(request, state):
    """Protect the current mention, even in a mixed message. A later personal correction can retire only
    the speaker's literal targets. Unattributed or third-party statements remain protected in this stretch."""
    _, said_now = read([request.text])
    if said_now:
        return True
    active = set()
    before = [turn.text for turn in state.history if turn.role == 'traveler']
    for text in (*before, request.text):
        if not _TRIGGER.search(text):
            continue
        _, positive = read([text])
        updated = _updated(active, text, positive)
        if updated is not None:
            active = updated
        elif positive:
            return True
    return bool(active)


def offer(request, state):
    """The offer for this turn, or None. Made when this message brings up an allergy (and does not only take one back), and
    either it is the first time in this stretch or it adds a food to what was said before: not on a repeat, not on a take-back,
    not on a removal."""
    _, said_now = read([request.text])
    if not said_now:
        return None
    before = [turn.text for turn in state.history if turn.role == 'traveler']
    prior, prior_mentioned = read(before)
    now, _ = read(before + [request.text])
    if prior_mentioned and not (now - prior):
        return None
    return OfferShow('allergy_offer', tuple(key for key in KEYS if key in now))
