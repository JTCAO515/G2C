"""Step 6 checks that hold the answer to the safety rules (#2661). The rules live in cj_api.lio_safety_gate, as the
gate's do: this package holds no regular expressions for the traveler's message.
"""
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
    import json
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


def _items(draft, constraints):
    """The items this answer recommends, as safety_items.Item, in the answer's order; the first restaurant and the first
    place or restaurant are the main ones (lead)."""
    from ..lio_safety_recommended import absent, find, sentences
    from .safety_items import Item
    asked = any(card.kind == 'ask' for card in draft.show)
    places = _places(draft.evidence)
    told = sentences(draft.text)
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
        for names, code in places:
            spots = [spot for spot in (find(name, sentence.text) for name in names) if spot >= 0]
            if spots and sentence.counts(min(spots)):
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
