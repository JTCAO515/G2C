"""Step 6 checks that hold the answer to the safety rules (#2661). The rules live in cj_api.lio_safety_gate, as the
gate's do: this package holds no regular expressions for the traveler's message.
"""
from functools import lru_cache
from itertools import pairwise
import json
from string import ascii_lowercase

from .data import Problem


def lost_passport_steps(draft, request, state, route, cards):
    """A question about a lost passport that the gate gives no reviewed lead for ("如果护照丢了怎么办"): the answer still
    says to report it to the police and to go to the embassy or consulate."""
    from ..lio_safety_gate import answer_lacks
    lines = answer_lacks(request.text, draft.text)
    if not lines:
        return ()
    return (Problem('lost_passport_steps', 'The traveler asks what to do about a lost passport. The answer must also '
                                           'say these steps, in its own words: ' + ' '.join(lines)),)


# S-4b (#2984): the recommended items of this turn against the traveler's constraints (#2661 §3), through R-2b's
# safety_items. Items come from this turn's place lookups (name and Gaode category, never the traveler's words) and
# from the dishes and activities a recommending sentence names; the answer's own words only say what was recommended
# and what it said about it (lio_safety_recommended). Observe first: moving to enforce needs the observe numbers and
# the coordinator's approval (#2986).
FOOD_PLACE = '05'  # Gaode 050000: food and beverage
HALAL_FAMILY = ('halal', 'no_pork')


def _places(evidence):
    """(name, typecode) of every place this turn's lookups returned, in order, each once."""
    out, seen = [], set()
    for content in evidence:
        try:
            data = json.loads(content)
        except ValueError:
            continue
        results = data.get('results') if type(data) is dict else None
        for result in results if type(results) is list else ():
            body = result.get('result') if type(result) is dict else None
            rows = body.get('places') if type(body) is dict else None
            for place in rows if type(rows) is list else ():
                if type(place) is not dict or type(place.get('name_zh')) is not str:
                    continue
                code = place.get('typecode')
                code = code.get('value') if type(code) is dict else code
                english = place.get('official_name_en')
                english = english.get('value') if type(english) is dict else english
                names = tuple(name for name in (place['name_zh'], english) if type(name) is str and name)
                if names not in seen:
                    seen.add(names)
                    out.append((names, code if type(code) is str else None))
    return out


def _restaurant(code, name):
    from ..lio_safety_recommended import looks_like_restaurant
    if code is None:
        return looks_like_restaurant(name)  # no category: the name decides, so the halal rules are not skipped
    return any(part.startswith(FOOD_PLACE) for part in code.split('|'))


# S-4c (#2985). The v1 reader has a closed set of top-level fields. Keep the action vocabulary
# under notes, validate it once like the other bilingual lists and cache only the vocabulary.
@lru_cache(maxsize=1)
def _actions():
    from cj_strict_json import reject_duplicates
    from ..lio_safety_constraints import PATH, ConstraintsError, _words
    data = json.loads(PATH.read_text(encoding='utf-8'), object_pairs_hook=reject_duplicates(ConstraintsError, 'repeated key'))
    actions = data['notes']['actions']
    for key in ('recommend', 'exclude', 'contrast', 'explain', 'postfix'):
        pair = actions[key]
        _words(pair, 'notes.actions.' + key)
        if not pair['zh'] or not pair['en']:
            raise ConstraintsError('empty action list: ' + key)
    actions['postfix'] = frozenset(actions['postfix']['zh'] + actions['postfix']['en'])
    return actions


def _spans(text, pair):
    """Literal action phrases in normalized text. No plural suffix on verbs, and no 'try' in 'country'."""
    for language, words in pair.items():
        for word in words:
            start = text.find(word)
            while start >= 0:
                end = start + len(word)
                if language == 'zh' or ((not start or text[start - 1] not in ascii_lowercase)
                                        and (end == len(text) or text[end] not in ascii_lowercase)):
                    yield start, end
                start = text.find(word, end)


def _matches(text, pair):
    return next(_spans(text, pair), None) is not None


def _before_warning(raw, actions):
    """Keep only the object between an earlier action and a later warning. This keeps 'try A if
    you don't have B' without treating 'A 建议不要吃' as a recommendation of A."""
    from ..lio_safety_recommended import _RECOMMEND, _WARN
    warning = _WARN.search(raw)
    stop = min((start for start, _ in _spans(raw, actions['exclude'])),
               default=len(raw))
    if warning:
        stop = min(stop, warning.start())
    if stop == len(raw):
        return None  # the warning matched only after folding spaces, so its offset is unknown
    prefix = raw[:stop]
    verb = _RECOMMEND.search(prefix)
    first = min((end for _, end in _spans(prefix, actions['recommend'])),
                default=stop)
    if verb:
        first = min(first, verb.end())
    return (first, stop) if first < stop else None


def _recommendations(sentence, listing):
    """Scope actions to their objects. Retain #2984's list headings and continuation items, but don't
    carry a recommendation backwards to an explanation or across a warning ('try A rather than B')."""
    from ..lio_safety_recommended import _CLAUSE, _WARN, _recommending
    actions = _actions()
    active = listing
    excluded = []
    recommends = False
    pending = None  # first bare item in a comma-separated group awaiting a trailing action
    for clause in _CLAUSE.finditer(sentence.text):
        separator = sentence.text[clause.start() - 1] if clause.start() else ''
        reminder = clause.span() in sentence.unverified_clauses
        if separator not in (',', '、'):
            pending = None
        if separator == ';' and not reminder:
            active = False
        contrasts = {start for start, _ in _spans(clause.group(), actions['contrast'])}
        cuts = sorted({0, len(clause.group()), *contrasts})
        for start, end in pairwise(cuts):
            raw = clause.group()[start:end]
            part = ' '.join(raw.split())
            group, pending = pending, None
            if group is not None and part in actions['postfix']:
                del excluded[group:]  # '红烧肉、牛肉面，我推荐' applies to both
                active = True
            elif _WARN.search(part) or _matches(part, actions['exclude']):
                earlier = _before_warning(raw, actions)
                if earlier:
                    first, stop = earlier
                    excluded.append((clause.start() + start, clause.start() + start + first))
                    recommends = True
                    start += stop
                active = False
            elif (_matches(part, actions['recommend']) or _recommending(part)
                  or (sentence.recommends and part.startswith('去'))):
                active = True
            elif not reminder and _matches(part, actions['explain']):
                # A verification reminder still needs the ask card (checked in _items).
                active = False
            elif not active:
                pending = len(excluded) if group is None else group
            if active:
                recommends = True
            else:
                excluded.append((clause.start() + start, clause.start() + end))
    return sentence._replace(recommends=recommends, warned=tuple(excluded)), active


def _sentences(text):
    """Only a heading opens a list. Each bullet inherits it independently of the other bullets' notes."""
    from ..lio_safety_constraints import normalize
    from ..lio_safety_recommended import _HEADING_END, _LIST_ITEM, _line_start, sentences
    plain = normalize(text)
    heading = False
    for sentence in sentences(text):
        line = _line_start(plain, sentence.start)
        marker = _LIST_ITEM.match(plain, line)
        bullet = marker is not None and '#' not in marker.group()
        scoped, ends_with_action = _recommendations(sentence, bullet and heading)
        if not bullet:
            heading = ends_with_action and bool(_HEADING_END.match(plain, sentence.end))
        yield scoped


def _items(draft, constraints):
    """The items this answer recommends, as safety_items.Item, in the answer's order; the first restaurant and the first
    place or restaurant are the main ones (lead)."""
    from ..lio_safety_recommended import absent, find
    from .safety_items import Item
    asked = any(card.kind == 'ask' for card in draft.show)
    places = _places(draft.evidence)
    told = list(_sentences(draft.text))
    # "not verified" about the food: a sentence's topic words, or the reader's food words in that same clause
    food = [sentence.unverified or any(any(constraints.scan_food(sentence.text[start:end]))
                                       for start, end in sentence.unverified_clauses) for sentence in told]
    items, lead_restaurant, lead_visit = [], False, False
    for index, sentence in enumerate(told):
        if not sentence.recommends:
            continue
        # the reminder may follow in the next sentence ("可以点担担面。菜单上看不出是否含花生，点菜前给店员看询问卡。")
        following = told[index + 1] if index + 1 < len(told) else None
        checked = asked and (food[index] or (following is not None and food[index + 1]))
        access_said = sentence.access_unverified or (following is not None and following.access_unverified)
        found = []
        # Mask only for place lookup, keeping offsets: a description can name the same place first.
        place_text = sentence.text
        if places and sentence.warned:
            chars = list(place_text)
            for start, end in sentence.warned:
                chars[start:end] = ' ' * (end - start)
            place_text = ''.join(chars)
        for names, code in places:
            spots = [spot for spot in (find(name, place_text) for name in names) if spot >= 0]
            if spots:
                found.append((min(spots), names, code))
        for _, names, code in sorted(found, key=lambda entry: entry[0]):  # the answer's order, not the lookup's
            restaurant = _restaurant(code, names[0])
            lead = not (lead_restaurant if restaurant else lead_visit)
            lead_restaurant = lead_restaurant or restaurant
            lead_visit = True
            halal_said = None  # nothing said; "not verified" without the ask card is not enough (safety_items)
            if sentence.halal_unverified or (following is not None and following.halal_unverified):
                halal_said = 'unverified' if asked else None  # "推荐老北京饭庄。清真情况未核实，请给店员看询问卡。"
            elif sentence.halal:
                halal_said = 'halal'
            items.append(Item('restaurant' if restaurant else 'place', names[0], typecode=code, lead=lead,
                              halal_said=halal_said, checked=checked,
                              access_said=access_said))
        dishes, words = constraints.scan_food(sentence.text)
        # a dish, or a food named by its ingredient ("这家的猪肉", "the braised pork"); not an ingredient in the "not
        # verified" reminder ("是否含花生未核实") or said to be absent ("没有猪肉"): those are what §3 asks the answer to say
        words = tuple(hit for hit in words if not (asked and sentence.reminded(hit.start)) and not absent(sentence.text, hit.start))
        items += [Item('dish', hit.term, checked=checked) for hit in (*dishes, *words) if sentence.counts(hit.start)]
        items += [Item('activity', hit.term) for hit in constraints.scan_activities(sentence.text)
                  if sentence.counts(hit.start)]
    return items


def _check(keys_of):
    def run(draft, request, state, route, cards):
        try:
            return _run(keys_of, draft, request, state)
        except Exception as error:  # noqa: BLE001 - an observing check never stops the answer (coordinator 998)
            # Traced as this check's own code, and logged (type only: no traveler text), so a check that breaks on
            # every turn is seen without reading traces. S-4d: check_error never counts as passed under enforce.
            import logging
            logging.getLogger(__name__).warning('LIO_SAFETY_CHECK_ERROR error=%s', type(error).__name__)
            return (Problem('check_error', 'The safety check could not run: ' + type(error).__name__ + '.'),)
    return run


def _run(keys_of, draft, request, state):
    from ..lio_safety_constraints import load
    from .safety_items import item_problems
    from .safety_profile import for_turn
    constraints = load()
    keys = keys_of(constraints, for_turn(request, state).keys)
    if not keys:
        return ()  # no constraint of this check: nothing to read
    problems, seen = [], set()
    for item in _items(draft, constraints):
        for problem in item_problems(constraints, keys, item):
            if (problem.code, problem.message) not in seen:
                seen.add((problem.code, problem.message))
                problems.append(problem)
    return tuple(problems)


halal = _check(lambda constraints, keys: tuple(key for key in keys if key in HALAL_FAMILY))
diet_allergy = _check(lambda constraints, keys: tuple(key for key in keys if key not in HALAL_FAMILY
                                                      and constraints.constraint(key).kind != 'mobility'))
mobility = _check(lambda constraints, keys: tuple(key for key in keys if constraints.constraint(key).kind == 'mobility'))
