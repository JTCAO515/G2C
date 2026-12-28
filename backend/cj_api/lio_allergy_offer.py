"""The allergy offer card a reply may carry (#3326, 旅客确认式, JT 12-18 option A).

Lio does not make the show-the-staff card. It offers to: this card names the foods of the nine the traveler seems to be
allergic to, as keys, and the App opens the allergy page with them ticked. The traveler removes and adds, and only the
traveler's tap makes the card for the staff, from the wording JT approved 2026-12-16 and the ticked names. So reading
for preselection need not be complete. Answer safety separately tracks what the traveler has not clearly withdrawn.

Red line: no word of the traveler's and none of the model's goes on this card. `offer` takes only what `read` finds, and
what `read` finds is a subset of KEYS in KEYS order; the card has no other field.
"""
from functools import lru_cache
import json
from pathlib import Path
import re

from .lio_allergy_card import _EATING, _ITEM, _ITEM_KEYS
from .lio_safety_constraints import normalize_safety_forms
from .lio_safety_said import _ALLERGY_THING, _NOT_FOOD as _NON_FOOD
from .lio_harness.data import OfferShow

ALLERGY_LEXICON_PATH = Path(__file__).with_name('lio_allergy_lexicon.v1.json')
I18N_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')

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


_RU_COCONUT = re.compile(r'(?<![а-я])кокосов\w*\s+орех\w*')
_RU_WALNUT = re.compile(r'(?<![а-я])грецк\w*\s+орех\w*')
_I18N_ALL_CLEAR_CLAUSE = re.compile(
    r'^(?:en fait[ ,]+)?(?:je )?n[\'’]?ai (?:plus (?:aucune )?|pas |aucune )?(?:d[\'’]?)?allergies?(?: alimentaires?)?$'
    r'|^(?:en fait[ ,]+)?(?:je )?ne suis (?:plus|pas) allergique(?: du tout)?$'
    r'|^(?:実は[、, ]*)?(?:私は|わたしは)?(?:もう)?(?:食物)?アレルギー(?:は|が)?(?:ありません|ない|治りました|治った)$'
    r'|^(?:на самом деле[ ,]+)?(?:у меня|у нас) (?:больше )?(?:нет|нету) (?:никак\w+ )?(?:пищев\w+ )?аллерги\w*$'
    r'|^(?:en realidad[ ,]+)?(?:ya )?no tengo (?:ninguna )?alergias?(?: alimentarias?)?$'
    r'|^(?:en realidad[ ,]+)?(?:ya )?no soy alergic[oa]$'
    r'|^(?:사실[ ,]+)?(?:저는|나는)? ?(?:식품 )?알레르기가? ?(?:없어요|없습니다|없어|아니에요|아닙니다|나았어요)$'
    r'|^(?:eigentlich[ ,]+)?(?:ich habe )?(?:keine|nicht mehr) (?:lebensmittel)?allergien?$'
    r'|^(?:eigentlich[ ,]+)?(?:ich bin )?(?:nicht|nicht mehr) allergisch$'
)
_I18N_FR_SPECIFIC = re.compile(
    r"\b(?:je suis|nous sommes|mon [\w-]+ est|ma [\w-]+ est) (?:aussi |tres |severement )?allergique\b"
    r"|\bj['’]?ai (?:une |des )?allergies?\b"
    r"|\ballergie (?:aux?|a la|a l['’]|severe|alimentaire)\b"
    r"|\ballergique (?:aux?|a la|a l['’])\b"
    r"|\bne suis (?:plus|pas) allergique\b"
    r"|\bn['’]?ai (?:plus(?: aucune)?|pas|aucune) (?:d['’]?)?allergies?\b"
    r"|\baucune allergie\b|\bplus d['’]?allergie\b"
)
_I18N_ES_SPECIFIC = re.compile(r'\balerg\w*|\banafilax\w*|\banafilact\w*|\bceliac\w*')
_I18N_DE_SPECIFIC = re.compile(
    r'\b(?:ich bin|wir sind|mein [\w-]+ ist|meine [\w-]+ ist) (?:auch |sehr |stark |schwer )?allergisch\b'
    r'|\bich habe (?:eine |starke |schwere )?(?:starke |schwere )?[a-z]*allergien?\b'
    r'|\b[a-z]+allergien?\b|\ballergisch gegen\b'
    r'|\bgegen\s+[^.;!?\n]{1,64}\s+allergisch\b'
    r'|\bkeine allergien?\b|\bnicht(?: mehr)? allergisch\b'
    r'|\bzoe?liakie\b|\bunvertrae?glichkeit\w*'
)
_I18N_LIST_NEGATION = re.compile(
    r'\b(?:nicht|kein\w*|pas|jamais|no|nunca|not|never|sin|sans|ohne)\b'
    r'|(?<![а-я])(?:не|нет|без)(?![а-я])'
    r'|不是|没有|なし|ない|없'
)
_I18N_QUESTION_DOUBT = re.compile(
    r"\bqu['’]?est-ce qu['’]?une allergie\b|\best-ce que je suis allergique\b|\bque es una alergia\b|\bsoy alergic[oa]\s*\?"
    r'|\bwas ist eine allergie\b|\bbin ich allergisch\s*\?'
    r'|アレルギーとは|アレルギーですか|что такое аллергия|есть ли у меня аллергия|알레르기가? ?뭐예요|알레르기인가요'
)
_I18N_CLAUSE_SPLIT = re.compile(
    r'([,，;；]+|\b(?:mais|pero|aber|но)\b|しかし|でも|ですが|ますが|けれど|けど|ものの|하지만|지만|는데|그런데)|(、+)'
)
_I18N_EXCEPTION = {
    'fr': re.compile(r"\b(?:sauf|hormis|excepte|a l['’]?exception|a part)\b|\bhors\b(?!\s*d['’]?oeuvre)"),
    'ja': re.compile(r'以外|を除[くき]|除い[てた]'),
    'ru': re.compile(r'(?<![а-я])(?:кроме|за исключением|помимо|исключая)(?![а-я])'),
    'es': re.compile(r'\b(?:excepto|aparte del?|con excepcion del?)\b|(?<!\ba )\bsalvo\b'),
    'ko': re.compile(r'외(?:에|의)|제외|빼고|(?<![가-힣])외(?![가-힣])'),
    'de': re.compile(r'\b(?:ausser|außer|abgesehen von|mit ausnahme von)\b'),
}


@lru_cache(maxsize=1)
def _load_allergy_lexicon():
    raw = json.loads(ALLERGY_LEXICON_PATH.read_text(encoding='utf-8'))
    allergens = {}
    for key in KEYS:
        by_locale = raw['allergens'][key]
        allergens[key] = {
            locale: tuple(re.compile(p) for p in by_locale.get(locale, ()))
            for locale in I18N_LOCALES
        }
    triggers = {loc: tuple(re.compile(p) for p in raw['triggers'].get(loc, ())) for loc in I18N_LOCALES}
    reactions = {loc: tuple(re.compile(p) for p in raw['reactions'].get(loc, ())) for loc in I18N_LOCALES}
    affirmations = {loc: tuple(re.compile(p) for p in raw['affirmations'].get(loc, ())) for loc in I18N_LOCALES}
    retractions = {loc: tuple(re.compile(p) for p in raw['retractions'].get(loc, ())) for loc in I18N_LOCALES}
    lang_qs = {loc: tuple(re.compile(p) for p in raw['language_questions'].get(loc, ())) for loc in I18N_LOCALES}
    uncertain = {loc: tuple(re.compile(p) for p in raw['uncertain'].get(loc, ())) for loc in I18N_LOCALES}
    non_food = {loc: tuple(re.compile(p) for p in raw['non_food'].get(loc, ())) for loc in I18N_LOCALES}
    return {
        'allergens': allergens,
        'triggers': triggers,
        'reactions': reactions,
        'affirmations': affirmations,
        'retractions': retractions,
        'lang_qs': lang_qs,
        'uncertain': uncertain,
        'non_food': non_food,
        'disclaimer_drafts': raw.get('disclaimer_drafts', {}),
    }


def disclaimer_draft_status():
    """Return review status of all 5-locale allergy disclaimer drafts (I18N-03)."""
    drafts = _load_allergy_lexicon()['disclaimer_drafts']
    return {
        key: {loc: {'status': entry.get('status'), 'native_reviewed': bool(entry.get('native_reviewed', False))}
              for loc, entry in by_loc.items()}
        for key, by_loc in drafts.items()
    }


def _i18n_named(folded, locale):
    lex = _load_allergy_lexicon()
    cleaned = _RU_COCONUT.sub(' ', folded) if locale == 'ru' else folded
    peanut_text = _RU_WALNUT.sub(' ', cleaned) if locale == 'ru' else cleaned
    found = set()
    for key in KEYS:
        target = peanut_text if key == 'peanut' else cleaned
        if any(pat.search(target) for pat in lex['allergens'][key][locale]):
            found.add(key)
    return found


def _i18n_detect_locales(folded):
    lex = _load_allergy_lexicon()
    out = []
    if _I18N_FR_SPECIFIC.search(folded):
        out.append('fr')
    elif _I18N_ES_SPECIFIC.search(folded):
        out.append('es')
    elif _I18N_DE_SPECIFIC.search(folded):
        out.append('de')
    for locale in ('ja', 'ru', 'ko'):
        if any(pat.search(folded) for pat in lex['triggers'][locale]) or any(pat.search(folded) for pat in lex['reactions'][locale]):
            out.append(locale)
    return tuple(out)


def _i18n_read_sentence(raw_sentence):
    """Return (added, strong_removed, mentioned) from 5-locale allergy lexicon on one normalized sentence."""
    _, folded = normalize_safety_forms(raw_sentence)
    locales = _i18n_detect_locales(folded)
    if not locales:
        return set(), set(), False
    lex = _load_allergy_lexicon()
    added, strong, mentioned = set(), set(), False
    for locale in locales:
        if any(pat.search(folded) for pat in lex['lang_qs'][locale]):
            continue
        if any(pat.search(folded) for pat in lex['uncertain'][locale]):
            continue
        if _I18N_QUESTION_DOUBT.search(folded):
            continue
        has_exception = bool(_I18N_EXCEPTION[locale].search(folded))
        pending_parts = []
        list_active = False
        pos = 0
        for edge in (*_I18N_CLAUSE_SPLIT.finditer(folded), None):
            end = edge.start() if edge is not None else len(folded)
            part = folded[pos:end].strip()
            pos = edge.end() if edge is not None else len(folded)
            is_ja_comma = edge is not None and edge.group(2) is not None
            is_plain_comma = (
                edge is not None
                and edge.group(1) is not None
                and set(edge.group(1)).issubset({',', '，'})
            )
            if not part:
                if not is_ja_comma:
                    pending_parts.clear()
                if not is_plain_comma:
                    list_active = False
                continue
            has_trigger = (
                any(pat.search(part) for pat in lex['triggers'][locale])
                if locale != 'fr'
                else bool(_I18N_FR_SPECIFIC.search(part))
            )
            has_reaction = any(pat.search(part) for pat in lex['reactions'][locale])
            has_affirm = any(pat.search(part) for pat in lex['affirmations'][locale])
            has_retract = any(pat.search(part) for pat in lex['retractions'][locale])
            if not (has_trigger or has_reaction or has_affirm or has_retract):
                if list_active and not _I18N_LIST_NEGATION.search(part):
                    cont_names = _i18n_named(part, locale)
                    if cont_names:
                        mentioned = True
                        added |= cont_names
                        list_active = is_plain_comma
                        continue
                list_active = False
                if is_ja_comma:
                    pending_parts.append(part)
                elif is_plain_comma and locale == 'de' and (
                    re.search(r'\bgegen\b', part) or bool(pending_parts)
                ):
                    pending_parts.append(part)
                else:
                    pending_parts.clear()
                continue
            clause = ('、' if locale == 'ja' else ', ').join((*pending_parts, part)) if pending_parts else part
            pending_parts.clear()
            names = _i18n_named(clause, locale)
            if not names and any(pat.search(clause) for pat in lex['non_food'][locale]):
                list_active = False
                continue
            if has_retract:
                list_active = False
                if not has_exception:
                    if names:
                        strong |= names
                    elif _I18N_ALL_CLEAR_CLAUSE.fullmatch(clause.rstrip('.!！。?？;；').strip()):
                        strong |= set(KEYS)
                continue
            if has_trigger or has_affirm or (has_reaction and names):
                mentioned = True
                added |= names
                list_active = is_plain_comma
            else:
                list_active = False
        if has_exception:
            exception_names = _i18n_named(folded, locale)
            if exception_names:
                mentioned = True
                added |= exception_names
    return added, strong, mentioned


def _i18n_is_pure_all_clear(text):
    _, folded = normalize_safety_forms(text)
    plain = folded.strip().rstrip('.!！。?？;；').strip()
    return bool(_I18N_ALL_CLEAR_CLAUSE.fullmatch(plain))


def _i18n_is_offer_candidate(text):
    _, folded = normalize_safety_forms(text)
    locales = _i18n_detect_locales(folded)
    if not locales:
        return False
    lex = _load_allergy_lexicon()
    for locale in locales:
        if any(pat.search(folded) for pat in lex['lang_qs'][locale]):
            return False
        if any(pat.search(folded) for pat in lex['uncertain'][locale]):
            return False
    if _I18N_QUESTION_DOUBT.search(folded):
        return False
    return True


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
        for orig_raw in _SENTENCES.findall(text):
            orig_sentence = orig_raw.strip()
            if not orig_sentence:
                continue
            i18n_added, i18n_strong, i18n_mentioned = _i18n_read_sentence(orig_sentence)
            if i18n_mentioned or i18n_strong:
                mentioned |= i18n_mentioned
                keys = (keys - i18n_strong) | (i18n_added - i18n_strong)
                continue
            raw = orig_raw.translate(_SIMPLE)
            sentence = raw.strip()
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
    i18n_active = set()
    before = [turn.text for turn in state.history if turn.role == 'traveler']
    for text in (*before, request.text):
        _, folded = normalize_safety_forms(text)
        if _i18n_detect_locales(folded):
            if _i18n_is_pure_all_clear(text):
                i18n_active.clear()
                active.clear()
                continue
            for orig_sent in _SENTENCES.findall(text):
                orig_sent = orig_sent.strip()
                if not orig_sent:
                    continue
                added, strong, mentioned = _i18n_read_sentence(orig_sent)
                if mentioned:
                    i18n_active.update(added if added else {'__other__'})
                    if strong != set(KEYS):
                        i18n_active -= strong
                elif strong:
                    if strong == set(KEYS):
                        i18n_active.clear()
                    elif strong <= i18n_active:
                        i18n_active -= strong
            continue
        if not _TRIGGER.search(text):
            continue
        _, positive = read([text])
        updated = _updated(active, text, positive)
        if updated is not None:
            active = updated
        elif positive:
            return True
    return bool(active or i18n_active)


# Only preselection needs evidence of a declaration. The answer rewrites above still read the
# original messages, including possible allergies, language questions and quoted statements.
_FOR_OFFER = str.maketrans('譯設許確員務廳廚師麼讀貓藥塵寵見當節給講寫語詞簡稱縮達單幫張製備嚴準認發帶攜隨請話樣該實舉裡麵湯醬飯衛醫險腎筆並時動導應著盤誰兒寶媽進',
                            '译设许确员务厅厨师么读猫药尘宠见当节给讲写语词简称缩达单帮张制备严准认发带携随请话样该实举里面汤酱饭卫医险肾笔并时动导应着盘谁儿宝妈进')
_ZH_SEVERITY = (r'会?(?:有(?:过敏性)?(?:休克|窒息|生命危险|严重(?:过敏)?反应)|'
                r'(?:过敏性)?休克|窒息|危及(?:生命)?|致命|很?严重|送医|进医院|出事)')
_ZH_DISH_SUBJECT = r'(?:这道菜|这个菜|那道菜|那个菜|这盘|这碗|菜里|汤里|酱里|面里|饭里|里面|配料|食材|菜单|餐厅|饭店|店家|店里|后厨|厨师)'
_UNCERTAIN = re.compile(
    rf'假如|假设|如果|倘若|要是|当有人|可能(?!性?{_ZH_SEVERITY})|也许|好像|似乎|'
    rf'是否|是不是|会不会(?!{_ZH_SEVERITY})|对不对|'
    r'拿不准|未确认|待确认|说不准|没把握|不(?:是)?(?:太|很|能|敢|十分)?(?:确定|肯定)|[怀懷]疑|我猜|不是吧|例如|比如|举例|示例'
    r"|\b(?:if|unless|suppos(?:e|ing)|imagine|assuming|hypothetical(?:ly)?|maybe|might|possibly|probably|apparently|"
    r"unsure|uncertain|not (?:[a-z0-9%'-]+ ){0,2}(?:sure|certain|confirmed|convinced)|"
    r"(?:i|we) (?:have (?:my|our) )?doubts?(?! (?:about|if|whether) (?:this|that|the) (?:dish|food|sauce|restaurant))|"
    r"i (?:think|guess|suspect|wonder)|only a guess|do you think|seems? (?:to have|allergic)|"
    r"for example|for instance|i read that|am i|are we|do i have|or do i)\b")
# Modal possibility hedges ("could have", "may have", "can get") apply only to an allergy/reaction/retraction clause,
# never to polite food ordering ("Could I have the dumplings?") or severity ("and I can have a severe reaction.").
_UNCERTAIN_CLAIM = re.compile(
    r'吧[。.!！?？]*$'
    r'|\b(?:(?:could|may|might|would|can) (?:(?:i|we|they|he|she|(?:my|our) [\w-]+) )?'
    r'(?:(?:also|well|actually|just) )?(?:be|get|experience|have)|'
    r'is it possible(?! to )|could it be|there (?:is )?(?:a|any) (?:chance|possibility)|whether)\b')
_LANGUAGE = re.compile(
    r'翻译|译成|怎么说|如何说|怎么读|例句|造句|引用'
    r'|\b(?:translat\w*|rephrase|paraphrase|pronounce|phrase|example|how (?:do|would|can) (?:i|you) say)\b')
# A wording question can name its object before the request, even across a comma.
# Keep language names tied to a speech/writing task or a short target ("in Chinese?").
# "Chinese food" and "Chinese restaurants" are not requests for vocabulary.
_ZH_LANGUAGE = r'(?:[\u4e00-\u9fff]{1,4}[语文]|普通话)'
_EXPRESSION = r'(?:说|讲|写|念|读|拼|表[达示述]|称呼|翻)'
_WORDING = re.compile(
    rf'(?:怎么|怎样|如何|咋)(?:(?:用|在)?{_ZH_LANGUAGE}(?:里|来)?)?{_EXPRESSION}'
    rf'|(?:用|以)(?:什么)?{_ZH_LANGUAGE}(?:来)?{_EXPRESSION}|翻成|英译|中译'
    r'|这句|说法|叫法|写法|用词|单词|哪个词|什么词|简称|简写|缩写|发音|拼音|词汇|这个词'
    r'|\b(?:word(?:s|ing)?|term(?:s|inology)?|abbreviat\w*|acronym|short (?:form|for)|equivalent|pronunciat\w*|pronounc\w*|spelling)\b'
    r'|\b(?:how|what) (?:to |(?:do|does|would|can|could|should) (?:i|we|you|one) )(?:say|write|express|spell|put|call|explain|convey|tell someone|phrase)\b'
    r'|\b(?:how (?:is|are) (?:it|this|that|these|those) (?:said|written|spelled)|way to say)\b')
_SENTENCE_CHECK = re.compile(
    r'(?:这句|这句话|那句|这|它)[\u4e00-\u9fff]{0,4}(?:对吗|正确吗|对不对|怎么说|怎么讲|怎么写)|^(?:请问)?(?:对吗|正确吗)[?？]?$'
    r'|\b(?:is|are) (?:that|this|the) (?:sentence|phrase|wording|translation) (?:correct|right|accurate)\b'
    r'|\bis (?:that|this) (?:correct|right|accurate)\s*[?？]?$')
_BACK_REF = re.compile(r'这句|这个词|这句话|那句|刚才|上面|\b(?:that|this|it|these|those|the sentence|the phrase|the word)\b')
_QUOTED_SPAN = re.compile(r'["“「『][^"”」』]{1,64}["”」』]')
_EXPLICIT_WORDING_TARGET = re.compile(r'\b(?:pronounce|spell)\s+[a-z0-9-]+\b')
_LANG_NAME = r'(?:english|mandarin(?: chinese)?|chinese|cantonese|french|spanish|japanese|korean|german|en|zh)'
_TARGET = re.compile(
    rf'(?:过敏|allerg(?:y|ies)|allergic to {_FOODS})[\s,，:：—(（-]*(?:用|的)?'
    rf'(?:{_ZH_LANGUAGE}(?=$|[?？!！)）。，,]|里|怎么|是|叫|版|用|有|该|比较)'
    rf'|(?:in )?{_LANG_NAME}(?: please)?[.?!）)]*$)'
    rf'|\b(?:{_LANG_NAME} for\b|in {_LANG_NAME} *[:：]|(?:write|say|express) [^,，?？]{{0,64}}in {_LANG_NAME}\b)')
_STAFF = re.compile(r'(?:给|让|讓|告[诉訴]|跟|向|在|和)(?:这家|那家|餐馆)?(?:店员|服务员|餐厅|后厨|厨师)'
                    r'|\b(?:for|to|tell|show|at|so) (?:the |a |my |our )?(?:waiters?|waitress(?:es)?|staff|servers?|chefs?|kitchen|restaurant)\b')
_PERSONAL = re.compile(
    r'(?:我|他|她|孩子|朋友|同伴|对)[^，,。？！]{0,24}过敏'
    r"|\b(?:\w+ (?:am|are|is)|\w+['’](?:m|s|re)) (?:\w+ ){0,2}allergic\b(?! reactions?\b)"
    r"|\b(?:my|our|his|her|their|\w+ (?:(?:also|still) )?(?:has|have)|worried (?:about|over)) (?:[\w-]+ ){0,5}(?:allerg(?:y|ies)|coeliac|celiac)\b")
# The speaker reports a reaction. A question about what a reaction is or who can get one is not a report.
_REACTION = re.compile(
    r"^(?:i|we|he|she|they|(?:my|our) (?:[\w'-]+ ){0,2}[\w'-]+) "
    r"(?:gets?|got|have|has|had|experience[sd]?) (?:an? )?(?:[\w-]+ ){0,2}allergic reactions?\b")
_LABEL = re.compile(rf'^(?:{_FOODS} *(?:allerg(?:y|ies)|过敏)|allergic to |过敏的是|食物过敏|过敏[。.!！]?$)')
_DOUBT = re.compile(r'什么是|是什么|什么意思|过敏吗|过敏是怎么|过敏有什么症状|常见吗|^(?:am|are|is|do|does) (?!there |this |it )[^,?]{0,32}allerg'
                    r'|\b(?:how common|meaning|mean)\b')
_EXTRA_NON_FOOD = re.compile(r'\b(?:seasonal|bees?|wasps?|grass|mou?ld)\b|季节性|蜂蜇|霉菌')
_ALSO_FOOD = re.compile(rf'(?:\band |和|、|^ to ){_FOOD}')
_EXCEPTION = re.compile(r'除了|\bexcept\b')
_LIST_PART = re.compile(
    rf'(?:(?:(?:and|or) )?(?:also )?(?:to )?|(?:还有|以及|也)?(?:我|他|她)?对?){_FOODS}(?: too| as well| please)?[。.!！]?')
_REQUEST_CONDITION = re.compile(
    r"^(?:if (?:(?:it(?: is|['’]s) )?(?:possible|convenient)|you (?:can|have time))\b|如果(?:可以|方便|有可能)(?:的[话話])?)[,，\s]*")
_NEXT = re.compile(r'([，,]|\b(?:but|however)\b|但是?|不过(?!敏))')
_QUOTE_SUFFIX = re.compile(r'([，,。？！?!;；\n]|\b(?:but|however)\b|但是?|不过(?!敏))')


def _uncertain(before, *, in_claim=False):
    text = _REQUEST_CONDITION.sub('', before.strip())
    match = _UNCERTAIN.search(text)
    if match:
        # "Can I eat here if I am allergic ...?" states a constraint while asking about the meal.
        if (match[0] == 'if' and _EATING.search(text[:match.start()])
                and re.match(r"\s+(?:i am|i have|i['’]m|we are|we have|my |our )", text[match.end():])):
            return False
        # "So please check if the sauce contains peanuts" / "please check if there are peanuts" asks about a dish.
        if match[0] == 'if' and not in_claim:
            if re.match(r"\s+(?:(?:(?:this|that|the) (?:dish|food|sauce|soup|meal|restaurant|place|kitchen)|it) "
                        r"(?:contains?|has|uses?|includes?)\b)", text[match.end():]):
                return False
            if (re.search(r'\b(?:check|ask|see|confirm|verify|know|sure|certain|unsure)\b', text[:match.start()])
                    and re.match(rf"\s+there (?:is|are)(?: any)? {_FOODS}(?: oil| sauce| powder| paste)?\b(?!.{0,12}\ballerg)",
                                 text[match.end():])):
                return False
        # Allow dish-ingredient possibility ("这道菜可能有花生", "菜里是否含有花生") only when a dish subject is named.
        if (not in_claim and match[0] in ('可能', '是否', '会不会')
                and re.search(_ZH_DISH_SUBJECT, text[:match.start()])
                and re.match(r'(?:含(?:有)?|放(?:了)?|加(?:了)?|用(?:了)?|有)(?![^，,。；;]{0,10}过敏(?!原))',
                             text[match.end():])):
            return False
        return True
    return bool(in_claim and _UNCERTAIN_CLAIM.search(text))


_ADJUNCT_CLAIM = re.compile(
    r'^(?:(?:and|so|plus|also) )?(?:'
    r'(?:(?:i|we|he|she|they|(?:my|our|his|her|their) [\w-]+) )?(?:always |also )?'
    r'(?:carry|carries|carried|have|has|had|bring|brings|brought|keep|keeps) '
    r'(?:an? |my |our |his |her |their )?(?:epi-?pens?|epinephrine(?: auto-?injectors?)?)'
    r'(?: with (?:me|us|him|her|them))?(?: (?:just )?in case| everywhere| at all times)?'
    r'|(?:it |this |that )?(?:is (?:an? )?)?(?:anaphylaxis|anaphylactic)(?: risk| reaction| shock)?'
    r'|(?:(?:it|this|that) )?(?:causes?|can cause|may cause|might cause|triggers?) '
    r'(?:anaphylaxis|anaphylactic (?:shock|reactions?))'
    r'|(?:(?:i|we|he|she|they|(?:my|our|his|her|their) [\w-]+) )?'
    r'(?:(?:have|has|had|get|gets|got|experience[sd]?)|(?:can|may|might) (?:have|get|experience|cause|lead to)) '
    r'(?:an? )?(?:(?:severe|fatal|life-threatening) )?(?:anaphylaxis|anaphylactic (?:shock|reactions?)|allergic reactions?)'
    r'|(?:(?:而且|并且|同时|所以|不过|但)?(?:我|他|她|我们|孩子)?(?:随身)?'
    r'(?:带[了着]?|备[了着]?|有|携带[了着]?)(?:一支|一个|着|了)? ?(?:epi-?pen|肾上腺素(?:自动)?(?:注射)?笔))'
    r'|(?:(?:而且|并且|同时|所以|不过|但)?(?:我|他|她|我们|孩子)?(?:可能)?会?(?:有|出现|引发|导致)?(?:过敏性休克|严重过敏反应))'
    r')$'
)
_SEVERITY_MODAL = re.compile(
    r'^(?:(?:and|so|plus) )?(?:it|this|that) (?:can|may|might) be (?:fatal|deadly|severe|dangerous|life-threatening)$')
_ZH_SEVERITY_HEDGE = re.compile(rf'(?:可能性?|会不会){_ZH_SEVERITY}')
_EN_REACTION_MODAL = re.compile(
    r'\b(?:can|may|might|could) (?:have|get|experience|cause|lead to) '
    r'(?:an? )?(?:(?:severe|fatal|deadly|dangerous|life-threatening) )?(?:reactions?|anaphylaxis|shock)\b')


def _adjunct(part):
    """Emergency-medication or anaphylaxis/severity adjunct that never adds a food or stands alone."""
    plain = part.rstrip('.。!！?？;；').strip()
    if (not plain or _ASKING.search(part) or _DOUBT.search(plain) or _TAKEN_BACK.search(plain)
            or _WORDING.search(plain) or _TARGET.search(plain) or _FIND.search(plain)):
        return False
    return bool(_ADJUNCT_CLAIM.fullmatch(plain))


def _reported_reaction(text):
    """Only a direct report, including the message a traveler asks staff to hear."""
    if _REACTION.match(text):
        return True
    recipient = _STAFF.search(text)
    return recipient and _REACTION.match(text[recipient.end():].lstrip(' :：').removeprefix('that '))


_NO_OTHER_ALLERGY = re.compile(
    r'^(?:no (?:other|more|further|additional)(?: food)? allerg(?:y|ies)|(?:也|都)?没(?:有)?(?:别的|其他|更多)(?:食物)?过敏|无(?:别的|其他|更多)(?:食物)?过敏)[。.!！]?$')


def _nonfood_only(part):
    """A plain statement or retraction about a non-food allergy (pollen, medicine, pets) or 'no other allergies' — never a doubt or wording check."""
    if _NO_OTHER_ALLERGY.fullmatch(part):
        return True
    if _DOUBT.search(part) or _ASKING.search(part) or _WORDING.search(part) or _TARGET.search(part):
        return False
    reaction = _reported_reaction(part)
    nonfood = _NON_FOOD.search(part) or _EXTRA_NON_FOOD.search(part) or (not reaction and _ALLERGY_THING.search(part))
    if not nonfood or _FIND.search(part[:nonfood.start()]) or _ALSO_FOOD.search(part[nonfood.end():]):
        return False
    return bool(reaction or _PERSONAL.search(part) or _LABEL.search(part) or _TAKEN_BACK.search(part))


def _declaration(part):
    if _DOUBT.search(part) or (part.endswith(('?', '？')) and _STATED.fullmatch(part[:-1].strip())):
        return False
    reaction = _reported_reaction(part)
    nonfood = _NON_FOOD.search(part) or _EXTRA_NON_FOOD.search(part) or (not reaction and _ALLERGY_THING.search(part))
    if nonfood and not (_FIND.search(part[:nonfood.start()]) or _ALSO_FOOD.search(part[nonfood.end():])):
        return False
    return reaction or _PERSONAL.search(part) or _LABEL.search(part) or _TAKEN_BACK.search(part)


def _continuation(part):
    """A list continuation or correction can name food without repeating the allergy word."""
    return not _ASKING.search(part) and (_LIST_PART.fullmatch(part) or _TAKEN_BACK.search(part)
                                         or _NEGATING.search(part) or _clears(part) or _EXCEPTION.search(part))


def _task_scopes(text):
    """A closed quotation ends its task. The speaker can make an independent statement after it."""
    if not re.search(r"""(?<!\w)['‘]|["“「『]""", text):
        yield text
        return
    from .lio_flow_intake import _quoted_data_spans
    start = 0
    for left, right in _quoted_data_spans(text):
        quoted = text[left:right]
        prefix = text[start:left]
        lead = re.split(r'[.!?。！？;；\n]', prefix)[-1]
        task = _LANGUAGE.search(lead)
        if not task and not _TRIGGER.search(quoted):
            continue
        if task:
            if not _TRIGGER.search(quoted) and not _STAFF.search(lead) and _WORDING.search(lead):
                # An unrelated wording question such as 'How do you say "thank you" in Chinese?'
                tail = re.split(r'([.!?。！？;；\n])', text[right:right + 64], maxsplit=1)
                if re.fullmatch(rf'\s*(?:in {_LANG_NAME}(?: please)?)?\s*', tail[0]):
                    before_lead = prefix[:len(prefix) - len(lead)]
                    sep = max(lead.rfind(',', 0, task.start()), lead.rfind('，', 0, task.start()))
                    before_clause = lead[:sep] if sep != -1 else ''
                    after_clause = lead[sep + 1:] if sep != -1 else lead
                    if (_WORDING.search(after_clause) and not _TRIGGER.search(after_clause)
                            and not _BACK_REF.search(after_clause)):
                        quoted_named = _named(quoted)
                        if ((quoted_named and (quoted_named & _named(before_clause)))
                                or (before_clause.strip() and _BACK_REF.search(quoted))):
                            return
                        if before_lead.strip():
                            yield before_lead
                        if before_clause.strip():
                            yield before_clause
                        start = right + len(tail[0]) + (len(tail[1]) if len(tail) > 1 else 0)
                        continue
            # A quote inside an already started unquoted example (e.g. around just one food)
            # does not end that example or authorize a recipient named in the source.
            header, *source = re.split(r'[:：]', lead, maxsplit=1)
            if not _STAFF.search(header) and ((source and source[0].strip()) or _TRIGGER.search(lead, task.end())):
                yield prefix
                return
        yield prefix
        # Only the request outside the quotation can identify the intended recipient.
        tail = re.split(r'[.!?。！？;；\n]', text[right:right + 96], maxsplit=1)[0].strip()
        recipient = _STAFF.search(lead) or _STAFF.match(tail)
        if not recipient and re.match(rf'(?:so |into |in |翻译|译成|用{_ZH_LANGUAGE})', tail):
            recipient = _STAFF.search(tail)
        if recipient and not _uncertain(lead, in_claim=True):
            message = quoted[1:-1].strip()
            if _PERSONAL.search(message) or _reported_reaction(message):
                yield message
        start = right
        # A postposed wording request still refers to the closed quotation. The next
        # clause or sentence can start a fresh, independently attributed statement.
        suffix = _QUOTE_SUFFIX.split(text[start:start + 96], maxsplit=1)
        if len(suffix) == 3 and not _TRIGGER.search(suffix[0]) and _WORDING.search(suffix[0]):
            start += len(suffix[0]) + len(suffix[1])
    yield text[start:]


def _outside_wording(raw, request):
    """A wording question can point back across a comma. Retain independently attributed
    declarations either side, including all the objects of an earlier food list.
    Return None when a wording question refers back to the declaration or retraction itself."""
    task = _LANGUAGE.search(request)
    if task and (request != raw or (not _ASKING.search(raw) and not _TRIGGER.search(raw, 0, task.start()))):
        return raw  # a leading translation command still owns its unquoted block
    cue = _WORDING.search(raw) or _TARGET.search(raw)
    if not cue:
        return '' if _LABEL.match(raw.strip()) and _LANGUAGE.search(raw) else raw
    left = max(raw.rfind(',', 0, cue.start()), raw.rfind('，', 0, cue.start())) + 1
    boundary = _NEXT.search(raw, cue.end())
    right = boundary.start() if boundary else len(raw)
    before, after = raw[:left], raw[right:]
    cue_text = raw[left:right]
    cue_named = _named(cue_text)
    before_named = _named(before)
    # "peanut allergy, how do I say that?" has no separate declaration. A second
    # allergy mentioned inside the wording clause gives that question its own object.
    # If it asks about the same allergen (or names none, without an unrelated quoted term),
    # veto the statement/retraction it checks.
    unrelated_quote = not cue_named and bool(_QUOTED_SPAN.search(cue_text)) and not _BACK_REF.search(cue_text)
    different_food = bool(cue_named) and not (cue_named & before_named)
    keep_before = (different_food or unrelated_quote) and _PERSONAL.search(before)
    if not keep_before and (_PERSONAL.search(before) or _TAKEN_BACK.search(before)):
        if (not cue_named and not unrelated_quote) or (cue_named & before_named):
            return None
    # Only a postposed cue closes an unquoted term. With a leading cue both halves of
    # "how do I say A but B?" belong to the example.
    keep_after = _TRIGGER.search(raw, 0, cue.start()) and _PERSONAL.search(after)
    return (before if keep_before else '') + (after if keep_after else '')


_ORDER = re.compile(
    r'吃什么|点什么|怎么点菜|这道菜|配料|菜单|餐厅|饭店|写卡|怎么办|'
    r'\b(?:what|where|how|which|whether|if|can|could|should)\b[^.!?]{0,60}\b(?:eat|order|avoid|dishes|restaurants?|menu|ingredients)\b')
_AND_CLAUSE = re.compile(
    r'(?<!\s)\s+(?=and\s+(?:i|we|he|she|they|my|our|his|her|their|what|is|are|do|does|how|'
    r'it\s+(?:is|causes?|(?:can|may|might)\s+(?:be|cause)\s+(?:fatal|deadly|severe|dangerous|life-threatening|anaphylactic)\b)|'
    r'(?:can|may|might)\s+(?:have|get|cause|lead\s+to)\s+(?:a\s+)?(?:severe\s+|fatal\s+|life-threatening\s+|anaphylactic\s+)?'
    r'(?:allergic\s+reactions?|anaphylaxis)\b|'
    r'could\s+i\s+have\b)\b)')


def _asking_claim(part):
    """A question about the claim or retraction itself (not how to eat, order, find options or tell staff)."""
    if not _ASKING.search(part):
        return False
    if _TAKEN_BACK.search(part):
        return True
    return not (_STAFF.search(part) or _ORDER.search(part) or _EATING.search(part)
                or re.match(r'(?:are there|what) .{0,24}options for ', part))


# Discard an entire, unambiguous menu question before reading the food list.
# A trailing keyword such as "order" is not enough to establish the scope of a doubt.
_ZH_DISH_OR_PLACE = (
    r'(?:这道菜|这个菜|那道菜|那个菜|这盘|这碗|菜里|汤里|酱里|面里|饭里|里面|配料里?|菜单里?|'
    r'餐厅|饭店|店家|店里|后厨|厨师|'
    r'(?![我你他她它这那谁][们]?|自己|本人|大家|孩子|朋友|同伴|家人|儿子|女儿|宝宝|老公|老婆|爸爸|妈妈|爸妈)[\u4e00-\u9fff]{2,8})'
)
_MEAL_DOUBT = re.compile(
    rf'(?:我(?:们)?)?(?:还|也)?(?:不(?:太|很)?确定|拿不准)(?:怎么点菜|(?:我们?)?(?:能|可以|应该|该)?[吃点]什么|'
    rf'(?:去哪|哪里|哪儿)(?:家)?(?:餐厅|饭店|饭馆)?(?:吃|吃饭|点菜)|'
    rf'{_ZH_DISH_OR_PLACE}(?:有没有|是否有|是否含(?:有)?|含不含|放没放|加没加|用没用|有无){_FOODS}(?:油|酱|粉|碎|制品|成分)?)'
    r"|(?:(?:and|so) )?(?:(?:i am |i['’]m |we are |we['’]re )?(?:not (?:quite )?(?:sure|certain)|unsure)"
    r"|(?:i|we) (?:do not|don['’]t) know) "
    rf'(?:(?:what|how|where) (?:to|(?:i|we) (?:can|should)) (?:eat|order)(?: here| tonight)?|'
    rf'which (?:restaurant|place|dish|food|item|option|menu)s? (?:is|are) safe(?: (?:to eat|for (?:me|us|him|her)))?|'
    rf'(?:if|whether) (?:(?:i|we) can eat (?:this|that|it)|'
    rf'there (?:is|are)(?: any)? {_FOODS}(?: oil| sauce| powder| paste)?'
    rf'(?: in (?:it|this|that|there|the (?:dish|food|sauce|soup|meal)))?|'
    rf'(?:(?:this|that|the) (?:dish|food|sauce|soup|meal|menu|item|plate|bowl|restaurant|place|kitchen|chef|cook|'
    rf'[a-z0-9\'-]+(?: [a-z0-9\'-]+){{0,3}})'
    rf'|(?!(?:i|we|you|he|she|they|my|our|his|her|their|someone|anyone|anybody|nobody|everyone|everybody|'
    rf'this|that|these|those|there|allergy|allergies)\b)'
    rf'[a-z0-9\'-]+(?: [a-z0-9\'-]+){{0,3}}'
    rf'|it) '
    rf'(?:contains?|has|have|uses?|used|includes?) {_FOODS}(?: oil| sauce| powder| paste)?))')
# A request to make a card is an action, not another declaration or authorization to make a staff card.
_CARD_REQUEST = re.compile(
    r'(?:你|您)?(?:能不能|能否|能|可不可以|可以)?(?:请|請|麻烦)?(?:(?:帮我|给我|为我)?(?:写|做|制作|生成|准备)|给我|我(?:需)?要)'
    r'(?:一?[张个個])?(?:中文|英文)?(?:食物)?(?:过敏)?卡(?:片)?(?:给(?:服务员|店员|厨师|餐厅)看?)?(?:吗|呢|吧)?'
    r'|(?:(?:and|so) )?(?:(?:can|could|would|will) you )?(?:please )?(?:help me )?(?:(?:i )?(?:need|want)|make|write|create|prepare|generate|give)'
    r'(?: me| us)? (?:an? |the )?(?:chinese |english )?(?:food )?(?:allergy )?card'
    r'(?: for (?:me|us|her|him))?(?: in (?:chinese|english))?(?: please)?')
_CARD_WITH_CLAIM = re.compile(
    r'^(?:(?:and|so) )?(?:(?:can|could|would|will) you )?(?:please )?(?:help me )?'
    r'(?:(?:i )?(?:need|want)|make|write|create|prepare|generate|give)'
    r'(?: me| us)? (?:an? |the )?(?:chinese |english )?(?:food )?(?:allergy )?card'
    r'(?: in (?:chinese|english))? (?:for|saying(?: that)?|that says) (?P<claim>.+)$')
_REQUEST_JOIN = re.compile(r'(?<=过敏)| and ')


def _claim_text(part):
    """Preserve the spacing around conjunctions when dropping a separate request,
    or extract a real allergy declaration inside a card-making request."""
    plain = part.strip().rstrip('.。!！?？;；').strip()
    if _MEAL_DOUBT.fullmatch(plain) or _CARD_REQUEST.fullmatch(plain):
        return ''
    match = _CARD_WITH_CLAIM.fullmatch(plain)
    if match and (_PERSONAL.search(match['claim']) or _reported_reaction(match['claim'])):
        return ' ' + match['claim'] + ' '
    # A request can directly follow a declaration without a comma.
    for boundary in _REQUEST_JOIN.finditer(plain):
        if _CARD_REQUEST.fullmatch(plain, boundary.end()):
            return ' ' + plain[:boundary.start()] + ' '
    return part


def _split_clauses(raw):
    """Split on punctuation/contrast markers, and on 'and' starting a new subject/question clause."""
    parts = _NEXT.split(raw)
    if len(parts) == 1 and not _LANGUAGE.search(raw):
        chunks = _AND_CLAUSE.split(raw)
        if len(chunks) > 1:
            out = [chunks[0]]
            for chunk in chunks[1:]:
                out.extend((' ', chunk))
            return out
    return parts


def _independent(part, *, has_retraction=False):
    """Non-trigger clauses may not cast doubt on, hedge, or question the wording of the allergy statement."""
    plain = part.rstrip('.。!！?？;；').strip()
    if not plain:
        return True
    if _SEVERITY_MODAL.fullmatch(plain):
        return not has_retraction
    if has_retraction and (_ZH_SEVERITY_HEDGE.search(plain) or _EN_REACTION_MODAL.search(plain)):
        return False
    if _uncertain(plain) or _DOUBT.search(plain) or _SENTENCE_CHECK.search(plain):
        return False
    if _FINE.search(plain) and not _ASKING.search(part) and _FIND.search(plain) and _UNCERTAIN_CLAIM.search(plain):
        return False
    return True


def _declarations(scope):
    """Return accepted clauses, or None to veto the message before any additions or removals."""
    candidates = []
    relevant = _TRIGGER.search(scope) or _FIND.search(scope)
    has_retraction = bool(_TAKEN_BACK.search(scope))
    for raw in _SENTENCES.findall(scope):
        # An addressee inside an example after the colon does not make it an instruction to staff.
        request = re.split(r'[:：]', raw, maxsplit=1)[0]
        for_staff = _STAFF.search(request) and (_PERSONAL.search(raw) or _reported_reaction(raw))
        if relevant and not _TRIGGER.search(raw) and not _STAFF.search(raw):
            if _SENTENCE_CHECK.search(raw.strip()):
                return None
            if _WORDING.search(raw):
                # Allow an unrelated wording question ("How do I pronounce Sichuan?", '请问“谢谢”用中文怎么说？')
                # when it names an explicit target and does not refer back to the allergy sentence.
                if not _BACK_REF.search(raw) and (_QUOTED_SPAN.search(raw) or _EXPLICIT_WORDING_TARGET.search(raw)):
                    continue
                return None
        if for_staff:
            raw = _REQUEST_CONDITION.sub('', raw.strip())
        else:
            raw = _outside_wording(raw, request)
            if raw is None:
                return None
        parts = _split_clauses(raw)
        for index in range(0, len(parts), 2):
            parts[index] = _claim_text(parts[index])
            part = parts[index].strip()
            trigger = _TRIGGER.search(part)
            if not for_staff and _LANGUAGE.search(part):
                # Without a closing quotation the translation includes the rest of the task, even
                # another sentence. Conjunctions are part of the source, not evidence of a new speaker.
                return [*candidates, ''.join(parts[:index])]
            if not trigger and relevant and not _independent(part, has_retraction=has_retraction):
                return None
            if trigger and not _declaration(part) and _adjunct(part):
                if has_retraction:
                    return None
                parts[index] = ''
                continue
            if trigger and (_uncertain(part[:trigger.start()], in_claim=True)
                            or _ZH_SEVERITY_HEDGE.search(part[:trigger.start()])):
                # A standalone hypothetical question can precede an independent real statement.
                if candidates or any(parts[:index:2]) or not _ASKING.search(raw):
                    return None
                parts = []
                break
            if trigger and not _declaration(part):
                if _nonfood_only(part):
                    parts[index] = ''
                else:
                    return None
            elif trigger and (_asking_claim(part) or _uncertain(part[trigger.end():], in_claim=True)):
                return None
            elif not trigger and _FIND.search(part) and not _continuation(part):
                parts[index] = ''
        if any(parts[::2]):
            candidates.append(''.join(parts))
    return candidates


def _for_offer(text):
    """Apply the same selection to the current message and to each earlier traveler message."""
    if _i18n_is_offer_candidate(text):
        added, strong, mentioned = _i18n_read_sentence(text)
        if mentioned or strong:
            return [text]
        return []
    text = text.translate(_SIMPLE).translate(_FOR_OFFER).casefold()
    text = re.sub(r'[:：][ \t]*\n+', ': ', text)
    candidates = []
    for scope in _task_scopes(text):
        picked = _declarations(scope)
        if picked is None:
            return []
        candidates.extend(picked)
    return candidates


def offer(request, state):
    """The offer for this turn, or None. Made when this message brings up an allergy (and does not only take one back), and
    either it is the first time in this stretch or it adds a food to what was said before: not on a repeat, not on a take-back,
    not on a removal."""
    current = _for_offer(request.text)
    _, said_now = read(current)
    if not said_now:
        return None
    before = [part for turn in state.history if turn.role == 'traveler' for part in _for_offer(turn.text)]
    prior, prior_mentioned = read(before)
    now, _ = read(before + current)
    if prior_mentioned and not (now - prior):
        return None
    return OfferShow('allergy_offer', tuple(key for key in KEYS if key in now))
