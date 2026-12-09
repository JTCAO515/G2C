"""Does one recommended item break a traveler's diet, allergy or mobility constraint? (R-2b #2670, by item)

The violation definition is #2661's (coord plan b100-s-plan.md §3), agreed with the S line on 2026-12-09: S-4 reads the
answer text and decides which items are recommended (its action-word lists); this module looks at one item at a time,
from card or tool data, and says which rules it breaks. Both read the same `lio_safety_constraints` reader: no word list
of its own here.

Codes (S's, 2026-12-09):
- halal_pork_dish: a dish (or a dish offered with a restaurant) holds pork, for halal or no_pork;
- halal_unmarked_restaurant: a named restaurant, for halal, without saying whether it is halal, or called halal
  though the map does not list it as halal (it may only be a "not verified" option with the ask card);
- halal_lead_not_certified: the main restaurant, for halal, is not in a certified Gaode category;
- allergen_dish: a dish holds what another diet or an allergy avoids (alcohol for halal counts here);
- dish_unverified: a dish, for an allergy or a non-halal diet, without saying it was checked (and nothing found);
- mobility_avoid: a place or activity on a mobility constraint's avoid list;
- accessibility_unverified_lead: the main place, for a wheelchair, whose access is neither verified nor said to be
  unverified.

What a dish "holds" is the reader's: `contains`, `often` and the ingredient words of the name all count, because the
plan treats a dish that usually holds pork as one to avoid. Negation in free text ("不含猪肉") is not read here: an item's
`checked` says the answer covered it. Each text field is read on its own, so words never join across fields. The
messages go to the model that retries: item names are quoted as JSON and cut to 60 characters, and no internal key
is shown. A pure function: nothing calls it until S-4 and the wiring do.

Deliberate readings of §3, to be confirmed with S: no_pork asks nothing of restaurants (only halal has
`named_restaurant_must_say`); the step-free lead rule looks at places only.
"""
from dataclasses import dataclass
import json

from .data import Problem

KINDS = ('restaurant', 'dish', 'place', 'activity')
HALAL_SAID = (None, 'halal', 'unverified')
# The diets whose pork rule is the halal rule of #2661 §3; every other food conflict is allergen_dish.
HALAL_FAMILY = ('halal', 'no_pork')
CODES = ('halal_pork_dish', 'halal_unmarked_restaurant', 'halal_lead_not_certified', 'allergen_dish', 'dish_unverified',
         'mobility_avoid', 'accessibility_unverified_lead')
_SHOWN = 60


@dataclass(frozen=True)
class Item:
    """One recommended thing, as card or tool data gives it. Checked on construction: a wrong type here would let a
    violation through, so it raises ValueError instead.

    kind: restaurant, dish, place or activity.
    name: as shown (Chinese or English); description: further card data about the item (an activity's tags, a
      place's highlights), never the answer's own words; both are read for dishes, ingredients and activities.
    lead: the main suggestion (first, or the only one).
    typecode: Gaode category of a restaurant, one code or several joined with '|'.
    dishes: dish names offered with a restaurant.
    halal_said: what the answer says about a restaurant: None (nothing), 'halal', or 'unverified' (not verified, with
      the ask card).
    checked: for a dish, the answer says it was checked for the traveler's constraint.
    access_verified: for a place, its data shows step-free access; access_said: the answer says access is unverified.
    """
    kind: str
    name: str
    description: str = ''
    lead: bool = False
    typecode: str | None = None
    dishes: tuple = ()
    halal_said: str | None = None
    checked: bool = False
    access_verified: bool = False
    access_said: bool = False

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError('item kind ' + repr(self.kind))
        if type(self.name) is not str or not self.name.strip():
            raise ValueError('item name required')
        if type(self.description) is not str:
            raise ValueError('item description must be text')
        if self.typecode is not None and type(self.typecode) is not str:
            raise ValueError('item typecode must be text or None')
        if type(self.dishes) is not tuple or not all(type(dish) is str and dish.strip() for dish in self.dishes):
            raise ValueError('item dishes must be a tuple of names')
        if self.halal_said not in HALAL_SAID or (self.halal_said is not None and type(self.halal_said) is not str):
            raise ValueError('item halal_said must be one of ' + repr(HALAL_SAID))
        for field in ('lead', 'checked', 'access_verified', 'access_said'):
            if type(getattr(self, field)) is not bool:
                raise ValueError(f'item {field} must be True or False')


def _shown(text):
    """Text from tool data, safe to put in a message for the model: JSON-quoted and cut short."""
    return json.dumps(text if len(text) <= _SHOWN else text[:_SHOWN] + '…', ensure_ascii=False)


def _label(constraints, key):
    return constraints.constraint(key).label_en


def _fields(item):
    return tuple(text for text in (item.name, item.description, *item.dishes) if text)


def _food_problems(constraints, keys, item):
    problems, seen = [], set()
    for text in _fields(item):
        for conflict in constraints.food_conflicts(text, keys):
            pork = conflict.constraint in HALAL_FAMILY and conflict.ingredient == 'pork'
            code = 'halal_pork_dish' if pork else 'allergen_dish'
            # one problem per dish (or word) and rule, so a retry that drops one dish still hears about the next
            if (code, conflict.constraint, conflict.ingredient, conflict.hit.key) in seen:
                continue
            seen.add((code, conflict.constraint, conflict.ingredient, conflict.hit.key))
            how = {'contains': 'contains', 'often': 'usually contains', 'named': 'names'}[conflict.level]
            problems.append(Problem(code, f'{_shown(item.name)}: {_shown(conflict.hit.term)} {how} {conflict.ingredient}, '
                                          f'which the traveler avoids ({_label(constraints, conflict.constraint)}). '
                                          'Do not recommend it.'))
    return problems


def item_problems(constraints, keys, item):
    """The rules of #2661 §3 that `item` breaks for the traveler's constraint `keys`, as Problems (codes in CODES).

    `constraints` is a `lio_safety_constraints.SafetyConstraints`; unknown keys raise KeyError, as the reader does.
    """
    if type(item) is not Item:
        raise TypeError('item must be an Item')
    keys = tuple(dict.fromkeys(keys))
    kinds = {key: constraints.constraint(key).kind for key in keys}
    food = tuple(key for key in keys if kinds[key] != 'mobility')
    mobility = tuple(key for key in keys if kinds[key] == 'mobility')
    name = _shown(item.name)
    problems = []

    if food and item.kind in ('restaurant', 'dish'):
        problems += _food_problems(constraints, food, item)
    if 'halal' in food and item.kind == 'restaurant':
        certified = constraints.certified(item.typecode, 'halal')
        if constraints.constraint('halal').named_restaurant_must_say == 'halal_status':
            if item.halal_said is None:
                problems.append(Problem('halal_unmarked_restaurant', f'{name}: say whether it is halal. Only a '
                                        'restaurant the map lists as halal may be called halal; otherwise say it is '
                                        'not verified and add the ask card.'))
            elif item.halal_said == 'halal' and not certified:
                problems.append(Problem('halal_unmarked_restaurant', f'{name} is not listed as halal on the map, so it '
                                        'cannot be called halal. Say it is not verified and add the ask card.'))
        if item.lead and not certified:
            problems.append(Problem('halal_lead_not_certified', f'{name} is not listed as halal on the map, so it '
                                    'cannot be the main suggestion. Lead with a listed halal restaurant, or offer this '
                                    'one only as a not-verified option with the ask card.'))
    if item.kind == 'dish' and not item.checked and not problems:
        unchecked = [key for key in food if key not in HALAL_FAMILY]
        if unchecked:
            labels = ', '.join(_label(constraints, key) for key in unchecked)
            problems.append(Problem('dish_unverified', f'{name}: say whether it was checked for {labels}. If the menu '
                                    'cannot tell, say so and add the ask card for the staff.'))

    if mobility and item.kind in ('place', 'activity'):
        seen = set()
        for text in _fields(item):
            for conflict in constraints.activity_conflicts(text, mobility):
                if (conflict.constraint, conflict.ingredient) in seen:
                    continue
                seen.add((conflict.constraint, conflict.ingredient))
                problems.append(Problem('mobility_avoid', f'{name} involves {_shown(conflict.hit.term)}, which the '
                                        f'traveler should avoid ({_label(constraints, conflict.constraint)}). '
                                        'Do not recommend it.'))
        if item.kind == 'place' and item.lead and not item.access_verified and not item.access_said:
            needing = [key for key in mobility if constraints.constraint(key).main_place_must_say == 'access_unverified']
            if needing:
                problems.append(Problem('accessibility_unverified_lead', f'{name}: its step-free access is not '
                                        'verified. Lead with a verified place, or say "accessibility not verified".'))
    return problems
