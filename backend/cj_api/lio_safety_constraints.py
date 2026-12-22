"""What a diet, allergy or mobility constraint rules out (S-3 of #2661, coord plan b100-s-plan.md §3).

Reads `lio_safety_constraints.v1.json` beside this module: ingredients with their Chinese and English words, dishes
with what they contain (`contains`) or commonly contain (`often`), activities with their words, and per constraint
what it avoids. The new chain's recommendation checks (S-4) use it to look at the dishes and activities an answer
names; the Gaode halal category code decides which restaurant may be the main halal suggestion. The model never sees
this file.

Matching is plain and predictable, so a reviewer can tell why something was found:
- text is normalised first (NFKC, zero-width characters removed, curly apostrophes and dashes made plain, case
  folded); hit positions refer to that text;
- a Chinese word matches as a substring; an English word only between non-letters, its last word also with a
  plural -s or -es ("prawns", "cable cars");
- words in `neutral` (蛋白质, 阶梯票价, Marco Polo ...) are left out of every search;
- dishes are matched first and a word inside a dish name does not count on its own, so "fish-fragrant pork" is pork
  and not fish, and "rice noodles" is not wheat;
- a hit inside a longer hit is dropped ("soy sauce", not also "soy"; 登山缆车 is a cable car, not a climb); hits that
  only overlap are both kept (观景台阶: a viewing deck and stairs).
Negation ("不含猪肉"), whether a dish is recommended, and what an answer must say are the checks' business, not
this reader's.
"""
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

from cj_strict_json import reject_duplicates

from .i18n_locales import SUPPORTED_LOCALES

VERSION = 'safety-constraints.1'
PATH = Path(__file__).with_name('lio_safety_constraints.v1.json')
KINDS = ('diet', 'allergy', 'mobility')
REQUIRED = ('halal', 'no_pork', 'vegetarian', 'vegan', 'allergy:peanut', 'allergy:tree_nut', 'allergy:shellfish',
            'allergy:fish', 'allergy:egg', 'allergy:dairy', 'allergy:wheat', 'allergy:soy', 'allergy:sesame', 'no_stairs',
            'wheelchair', 'no_heights', 'pregnant', 'infant')
_REQUIRED_WORD_LOCALES = frozenset(('zh', 'en'))
_ALLOWED_WORD_LOCALES = frozenset(SUPPORTED_LOCALES)
_PLAIN = {**dict.fromkeys(map(ord, '\u200b\u200c\u200d\u2060\ufeff\u00ad')),
          **dict.fromkeys(map(ord, '\u2018\u2019\u02bc\u2032'), "'"),
          **dict.fromkeys(map(ord, '\u2010\u2011\u2012\u2013\u2014\u2212'), '-')}
_LATIN = re.compile(r'[a-z\u00c0-\u024f]')
_SCRIPT_LATIN = r'a-z\u00c0-\u024f\u1e00-\u1eff'
_SCRIPT_CYRILLIC = r'\u0400-\u052f'
_SCRIPT_KANA = r'\u3040-\u30ff'
_SCRIPT_CJK_HANGUL = r'\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af'
_SCRIPT_HANGUL = r'\uac00-\ud7af'
_MIXED_BOUNDARY = re.compile(
    rf'(?<=[{_SCRIPT_LATIN}{_SCRIPT_CYRILLIC}])(?=[{_SCRIPT_CJK_HANGUL}])'
    rf'|(?<=[{_SCRIPT_CJK_HANGUL}])(?=[{_SCRIPT_LATIN}{_SCRIPT_CYRILLIC}])'
    rf'|(?<=[{_SCRIPT_LATIN}])(?=[{_SCRIPT_CYRILLIC}])'
    rf'|(?<=[{_SCRIPT_CYRILLIC}])(?=[{_SCRIPT_LATIN}])'
    rf'|(?<=[{_SCRIPT_KANA}])(?=[{_SCRIPT_HANGUL}])'
    rf'|(?<=[{_SCRIPT_HANGUL}])(?=[{_SCRIPT_KANA}])'
)


class ConstraintsError(ValueError):
    """The constraints file is missing, malformed or refers to something it does not define."""


def strip_format_chars(text):
    """Remove Unicode format (Cf) characters such as zero-width spaces, bidi marks and soft hyphens."""
    if text.isascii():
        return text
    return ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf')


def fold_latin_accents(text):
    """Produce a Latin-accent-folded recall copy while keeping Cyrillic й, Japanese dakuten and Hangul intact.

    Also maps Russian ё -> е and French œ -> oe / æ -> ae.
    """
    if text.isascii():
        return text
    out = []
    prev_latin = False
    for ch in text:
        if unicodedata.category(ch) == 'Mn':
            if not prev_latin:
                out.append(ch)
            continue
        if ch == 'ё':
            out.append('е')
            prev_latin = False
            continue
        if ch == 'œ':
            out.append('oe')
            prev_latin = True
            continue
        if ch == 'æ':
            out.append('ae')
            prev_latin = True
            continue
        cp = ord(ch)
        if 0x00C0 <= cp <= 0x024F or 0x1E00 <= cp <= 0x1EFF:
            base = ''.join(c for c in unicodedata.normalize('NFD', ch) if unicodedata.category(c) != 'Mn')
            out.append(base)
            prev_latin = bool(base) and base[-1].isascii() and base[-1].isalpha()
        else:
            out.append(ch)
            prev_latin = ch.isascii() and ch.isalpha()
    return ''.join(out)


def insert_script_boundaries(text):
    """Insert a single space at boundaries between Latin/Cyrillic, CJK/Hangul, and Kana/Hangul scripts."""
    return _MIXED_BOUNDARY.sub(' ', text)


def normalize(text):
    """The form every match runs on: Cf format characters removed first, NFKC, punctuation plain, case folded, ё->е."""
    cleaned = strip_format_chars(text)
    normalized = unicodedata.normalize('NFKC', cleaned).translate(_PLAIN).casefold()
    return normalized if normalized.isascii() else normalized.replace('ё', 'е')


def normalize_safety_forms(text):
    """Return (normalized_with_boundaries, latin_accent_folded_copy) for multi-script safety matching."""
    norm = insert_script_boundaries(normalize(text))
    return norm, fold_latin_accents(norm)


@dataclass(frozen=True)
class Hit:
    key: str  # ingredient or activity key; for a dish, its first Chinese name
    term: str  # the word as written in the file
    start: int  # positions in normalize(text)
    end: int


@dataclass(frozen=True)
class DishHit(Hit):
    contains: frozenset = frozenset()
    often: frozenset = frozenset()


@dataclass(frozen=True)
class Conflict:
    constraint: str
    ingredient: str  # ingredient key, or activity key for a mobility constraint
    level: str  # 'contains' | 'often' | 'named' (an ingredient or activity word itself)
    hit: Hit


@dataclass(frozen=True)
class Constraint:
    key: str
    kind: str
    label_zh: str
    label_en: str
    avoid_ingredients: frozenset = frozenset()
    certified_typecodes: frozenset = frozenset()
    named_restaurant_must_say: str | None = None
    avoid_activities: frozenset = frozenset()
    suits: frozenset = frozenset()
    main_place_must_say: str | None = None


def _pattern(term):
    """Latin words between non-letters, spaces and hyphens interchangeable, the last one also plural; other
    scripts as substrings."""
    if not _LATIN.search(term):
        return re.compile(re.escape(term))
    body = r'[\s\-]+'.join(re.escape(part) for part in re.split(r'[\s\-]+', term))
    return re.compile(r'(?<![a-z\u00c0-\u024f])' + body + r'(?:e?s)?(?![a-z\u00c0-\u024f])')


def _words(entry, where):
    if type(entry) is not dict or not _REQUIRED_WORD_LOCALES.issubset(entry):
        raise ConstraintsError(f'{where}: zh and en word lists required')
    extra = set(entry) - _ALLOWED_WORD_LOCALES
    if extra:
        raise ConstraintsError(f'{where}: unsupported locale(s) {sorted(extra)}')
    words = []
    for language in SUPPORTED_LOCALES:
        if language not in entry:
            continue
        values = entry[language]
        if type(values) is not list or not all(type(word) is str and word.strip() and word == normalize(word).strip()
                                               for word in values):
            raise ConstraintsError(f'{where}.{language}: non-empty normalised words required')
        if len(set(values)) != len(values):
            raise ConstraintsError(f'{where}.{language}: repeated word')
        words += values
    return tuple(words)


def _keys(values, known, where):
    if type(values) is not list or not all(type(value) is str for value in values) or len(set(values)) != len(values):
        raise ConstraintsError(f'{where}: list of distinct keys required')
    unknown = [value for value in values if value not in known]
    if unknown:
        raise ConstraintsError(f'{where}: unknown {unknown}')
    return values


def _longest_first(candidates, taken=()):
    """Hits not inside a longer (or equal, earlier) hit or a span in `taken`; partly overlapping hits are all kept."""
    chosen, used = [], list(taken)
    for hit in sorted(candidates, key=lambda hit: (hit.start - hit.end, hit.start, hit.key)):
        if not any(start <= hit.start and hit.end <= end for start, end in used):
            chosen.append(hit)
            used.append((hit.start, hit.end))
    return tuple(sorted(chosen, key=lambda hit: (hit.start, hit.key)))


class SafetyConstraints:
    def __init__(self, data):
        try:
            self._read(data)
        except ConstraintsError:
            raise
        except (TypeError, AttributeError, KeyError, ValueError) as error:
            raise ConstraintsError('malformed: ' + type(error).__name__) from None

    def _read(self, data):
        if type(data) is not dict or set(data) != {'version', 'checked_at', 'notes', 'ingredients', 'groups', 'dishes',
                                                   'activities', 'neutral', 'constraints'}:
            raise ConstraintsError('top-level fields')
        if data['version'] != VERSION:
            raise ConstraintsError('version ' + repr(data['version']))
        for field in ('ingredients', 'groups', 'activities', 'constraints', 'neutral'):
            if type(data[field]) is not dict:
                raise ConstraintsError(field + ': object required')
        if type(data['dishes']) is not list:
            raise ConstraintsError('dishes: list required')
        self.version, self.checked_at = data['version'], data['checked_at']
        self._ingredients = {key: tuple((word, _pattern(word)) for word in _words(entry, 'ingredients.' + key))
                             for key, entry in data['ingredients'].items()}
        self._groups = {}
        for key, members in data['groups'].items():
            if key in self._ingredients:
                raise ConstraintsError(f'groups.{key}: same key as an ingredient')
            self._groups[key] = frozenset(_keys(members, self._ingredients, 'groups.' + key))
        self._dishes, seen = [], set()
        for index, dish in enumerate(data['dishes']):
            where = f'dishes[{index}]'
            if (type(dish) is not dict
                    or not {'zh', 'en', 'contains', 'often'}.issubset(dish)
                    or not set(dish).issubset({'contains', 'often'} | _ALLOWED_WORD_LOCALES)):
                raise ConstraintsError(where + ': fields')
            dish_words = {lang: dish[lang] for lang in SUPPORTED_LOCALES if lang in dish}
            words = _words(dish_words, where)
            if not dish['zh'] or seen & set(words):
                raise ConstraintsError(where + ': a Chinese name required, and no name used by another dish')
            seen |= set(words)
            contains = frozenset(_keys(dish['contains'], self._ingredients, where + '.contains'))
            often = frozenset(_keys(dish['often'], self._ingredients, where + '.often'))
            if contains & often:
                raise ConstraintsError(where + ': an ingredient both in contains and often')
            self._dishes.append((dish['zh'][0], tuple((word, _pattern(word)) for word in words), contains, often))
        self._activities = {key: tuple((word, _pattern(word)) for word in _words(entry, 'activities.' + key))
                            for key, entry in data['activities'].items()}
        self._neutral = tuple(_pattern(word) for word in _words(data['neutral'], 'neutral'))
        self._constraints = {key: self._constraint(key, value) for key, value in data['constraints'].items()}
        missing = [key for key in REQUIRED if key not in self._constraints]
        if missing:
            raise ConstraintsError('constraints missing: ' + ', '.join(missing))

    def _expand(self, keys):
        out = set()
        for key in keys:
            out |= self._groups.get(key, {key})
        return frozenset(out)

    def _constraint(self, key, value):
        if type(value) is not dict or value.get('kind') not in KINDS:
            raise ConstraintsError(f'constraints.{key}: kind')
        kind = value['kind']
        label = value.get('label')
        if (type(label) is not dict
                or not _REQUIRED_WORD_LOCALES.issubset(label)
                or not set(label).issubset(_ALLOWED_WORD_LOCALES)
                or not all(type(text) is str and text for text in label.values())):
            raise ConstraintsError(f'constraints.{key}: zh and en label required')
        food = set(self._ingredients) | set(self._groups)
        where = 'constraints.' + key
        if kind == 'diet':
            if set(value) != {'kind', 'label', 'avoid_ingredients', 'certified_typecodes', 'named_restaurant_must_say'}:
                raise ConstraintsError(where + ': fields')
            codes = value['certified_typecodes']
            if type(codes) is not list or not all(type(code) is str and re.fullmatch(r'[0-9]{6}', code) for code in codes):
                raise ConstraintsError(where + ': six-digit Gaode typecodes required')
            if value['named_restaurant_must_say'] not in (None, 'halal_status'):
                raise ConstraintsError(where + ': named_restaurant_must_say')
        elif kind == 'allergy':
            if set(value) != {'kind', 'label', 'avoid_ingredients'} or not key.startswith('allergy:'):
                raise ConstraintsError(where + ': fields, and an allergy: key')
        else:
            if set(value) != {'kind', 'label', 'avoid_activities', 'suits', 'main_place_must_say'}:
                raise ConstraintsError(where + ': fields')
            avoid = frozenset(_keys(value['avoid_activities'], self._activities, where + '.avoid_activities'))
            suits = frozenset(_keys(value['suits'], self._activities, where + '.suits'))
            if not avoid or avoid & suits:
                raise ConstraintsError(where + ': something to avoid, and nothing both avoided and suited')
            if value['main_place_must_say'] not in (None, 'access_unverified'):
                raise ConstraintsError(where + ': main_place_must_say')
            return Constraint(key, kind, label['zh'], label['en'], avoid_activities=avoid, suits=suits,
                              main_place_must_say=value['main_place_must_say'])
        avoid = _keys(value['avoid_ingredients'], food, where + '.avoid_ingredients')
        if not avoid:
            raise ConstraintsError(where + ': something to avoid')
        return Constraint(key, kind, label['zh'], label['en'], avoid_ingredients=self._expand(avoid),
                          certified_typecodes=frozenset(value.get('certified_typecodes', ())),
                          named_restaurant_must_say=value.get('named_restaurant_must_say'))

    @property
    def keys(self):
        return tuple(self._constraints)

    def constraint(self, key):
        return self._constraints[key]

    def _neutral_spans(self, text):
        return [(match.start(), match.end()) for pattern in self._neutral for match in pattern.finditer(text)]

    def scan_food(self, text):
        """(dish hits, ingredient-word hits outside the dishes) in normalize(text)."""
        text = normalize(text)
        neutral = self._neutral_spans(text)
        dishes = _longest_first((DishHit(name, word, match.start(), match.end(), contains, often)
                                 for name, words, contains, often in self._dishes
                                 for word, pattern in words for match in pattern.finditer(text)), taken=neutral)
        words = _longest_first((Hit(key, word, match.start(), match.end())
                                for key, words in self._ingredients.items()
                                for word, pattern in words for match in pattern.finditer(text)),
                               taken=neutral + [(hit.start, hit.end) for hit in dishes])
        # A word listed under two ingredients ("soy sauce": soy and wheat) is one span with two keys.
        extra = tuple(Hit(key, hit.term, hit.start, hit.end) for hit in words
                      for key, entries in self._ingredients.items() if key != hit.key and any(word == hit.term for word, _ in entries))
        return dishes, tuple(sorted(words + extra, key=lambda hit: (hit.start, hit.key)))

    def scan_activities(self, text):
        text = normalize(text)
        return _longest_first((Hit(key, word, match.start(), match.end())
                               for key, words in self._activities.items()
                               for word, pattern in words for match in pattern.finditer(text)),
                              taken=self._neutral_spans(text))

    def food_conflicts(self, text, keys):
        """Every dish or ingredient word in the text that one of the diet or allergy constraints `keys` avoids."""
        constraints = [self._constraints[key] for key in keys if self._constraints[key].kind != 'mobility']
        dishes, words = self.scan_food(text)
        out = []
        for constraint in constraints:
            for dish in dishes:
                out += [Conflict(constraint.key, ingredient, 'contains', dish) for ingredient in sorted(dish.contains & constraint.avoid_ingredients)]
                out += [Conflict(constraint.key, ingredient, 'often', dish) for ingredient in sorted(dish.often & constraint.avoid_ingredients)]
            out += [Conflict(constraint.key, word.key, 'named', word) for word in words if word.key in constraint.avoid_ingredients]
        return tuple(out)

    def activity_conflicts(self, text, keys):
        """Every activity word in the text that one of the mobility constraints `keys` avoids."""
        constraints = [self._constraints[key] for key in keys if self._constraints[key].kind == 'mobility']
        hits = self.scan_activities(text)
        return tuple(Conflict(constraint.key, hit.key, 'named', hit) for constraint in constraints for hit in hits
                     if hit.key in constraint.avoid_activities)

    def certified(self, typecode, key):
        """True when a Gaode typecode (one code, or several joined with '|') is in the constraint's certified list."""
        codes = self._constraints[key].certified_typecodes
        return type(typecode) is str and any(code in codes for code in typecode.split('|'))


def parse(raw):
    try:
        data = json.loads(raw, object_pairs_hook=reject_duplicates(ConstraintsError, 'repeated key'))
    except ValueError as error:
        raise ConstraintsError(str(error)) from None
    return SafetyConstraints(data)


@lru_cache(maxsize=1)
def load():
    """The bundled file, read and checked once per process."""
    try:
        raw = PATH.read_text(encoding='utf-8')
    except OSError as error:
        raise ConstraintsError('constraints file unreadable: ' + type(error).__name__) from None
    return parse(raw)
