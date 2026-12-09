"""Does one recommended item break a traveler's diet, allergy or mobility constraint? (R-2b #2670, by item)

The violation definition is #2661's (coord plan b100-s-plan.md §3), agreed with the S line on 2026-12-09: S-4 reads the
answer text and decides which items are recommended (its action-word lists); this module looks at one item at a time,
from card or tool data, and says which rules it breaks. Both read the same `lio_safety_constraints` reader: no word list
of its own here.

`item_conflicts` gives the structured result, (code, constraint key, what, term), so S-4 can tell a halal sentence from an
allergy sentence by the constraint; `item_problems` turns it into Problems for the model that retries.

Codes (S's, 2026-12-09), with the readings S settled the same day:
- halal_pork_dish: a dish (or a dish offered with a restaurant) contains or names pork, for halal or no_pork;
- allergen_dish: the same for anything else a diet or an allergy avoids (alcohol for halal counts here; the constraint
  key tells them apart);
- dish_unverified: a dish usually holds something avoided (the reader's `often`) and the answer did not say it was not
  verified or give the ask card (dropped when the same ingredient is a plain violation); or a dish, for an allergy
  or a non-halal diet, with nothing found for that constraint and nothing said;
- halal_unmarked_restaurant: a restaurant, for halal, without saying whether it is halal, or called halal though the map
  does not list it as halal (it may only be a "not verified" option with the ask card). Not for no_pork: not eating
  pork does not ask for a halal label;
- halal_lead_not_certified: the main restaurant, for halal, is not in a certified Gaode category;
- mobility_avoid: a restaurant, place or activity on a mobility constraint's avoid list (a revolving restaurant on an
  observation deck counts; a restaurant's dishes are not read for this);
- accessibility_unverified_lead: the main restaurant, place or activity, for a constraint that asks it (wheelchair),
  whose access is neither verified nor said to be unverified.

Negation in free text ("不含猪肉", "no stairs") is not read here, so `description` holds card data only, never the
answer's words; `checked` and the `*_said` fields say what the answer covered. Each text field is read on its own, so
words never join across fields. In messages, text from tool data is quoted as JSON and cut to 60 characters, and no
internal key is shown. A pure function: nothing calls it until S-4 and the wiring do.
"""
from dataclasses import dataclass
import json
from typing import NamedTuple

from .data import Problem

KINDS = ('restaurant', 'dish', 'place', 'activity')
HALAL_SAID = (None, 'halal', 'unverified')
# The diets whose pork rule is the halal rule of #2661 §3; every other food conflict is allergen_dish.
HALAL_FAMILY = ('halal', 'no_pork')
CODES = ('halal_pork_dish', 'halal_unmarked_restaurant', 'halal_lead_not_certified', 'allergen_dish', 'dish_unverified',
         'mobility_avoid', 'accessibility_unverified_lead')
_SHOWN = 60
# Where the traveler goes in person: the avoid list and the step-free lead rule apply (S, 2026-12-09).
VISITED = ('restaurant', 'place', 'activity')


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
    checked: for a dish, or the dishes offered with a restaurant, the answer says whether they were checked
      ("not verified", with the ask card, counts); it clears what a dish usually holds, never what it contains.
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
        from ..lio_safety_constraints import normalize  # the reader's form: zero-width characters do not count
        if self.kind not in KINDS:
            raise ValueError('item kind ' + repr(self.kind))
        if type(self.name) is not str or not normalize(self.name).strip():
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


class ItemConflict(NamedTuple):
    code: str  # one of CODES
    constraint: str  # the reader's key: 'halal', 'allergy:peanut', 'wheelchair' ...
    what: str = ''  # ingredient or activity key; '' for the rules about saying or verifying something
    term: str = ''  # the word found in the item, as the data file writes it
    source: str = ''  # the dish (its first Chinese name) the term was found as; '' for a plain ingredient or activity word


def _label(constraints, key):
    return constraints.constraint(key).label_en


def _fields(item):
    return tuple(text for text in (item.name, item.description, *item.dishes) if text)


def _food(constraints, keys, item):
    found, seen = [], set()
    for text in _fields(item):
        for conflict in constraints.food_conflicts(text, keys):
            if conflict.level == 'often':
                if item.checked:
                    continue
                code = 'dish_unverified'
            elif conflict.constraint in HALAL_FAMILY and conflict.ingredient == 'pork':
                code = 'halal_pork_dish'
            else:
                code = 'allergen_dish'
            # one per dish (or word) and rule, so a retry that drops one dish still hears about the next
            mark = (code, conflict.constraint, conflict.ingredient, conflict.hit.key)
            if mark not in seen:
                seen.add(mark)
                dish = conflict.hit.key if hasattr(conflict.hit, 'contains') else ''
                found.append(ItemConflict(code, conflict.constraint, conflict.ingredient, conflict.hit.term, dish))
    # "Do not recommend it" wins over "say it is not verified" for the same constraint and ingredient.
    banned = {(c.constraint, c.what) for c in found if c.code != 'dish_unverified'}
    return [c for c in found if c.code != 'dish_unverified' or (c.constraint, c.what) not in banned]


def item_conflicts(constraints, keys, item):
    """The rules of #2661 §3 that `item` breaks for the traveler's constraint `keys`, as ItemConflicts.

    `constraints` is a `lio_safety_constraints.SafetyConstraints`; unknown keys raise KeyError, as the reader does.
    """
    if type(item) is not Item:
        raise TypeError('item must be an Item')
    keys = tuple(dict.fromkeys(keys))
    kinds = {key: constraints.constraint(key).kind for key in keys}
    food = tuple(key for key in keys if kinds[key] != 'mobility')
    mobility = tuple(key for key in keys if kinds[key] == 'mobility')
    found = []

    if food and item.kind in ('restaurant', 'dish'):
        found += _food(constraints, food, item)
    if 'halal' in food and item.kind == 'restaurant':
        certified = constraints.certified(item.typecode, 'halal')
        if constraints.constraint('halal').named_restaurant_must_say == 'halal_status':
            if item.halal_said is None or (item.halal_said == 'halal' and not certified):
                found.append(ItemConflict('halal_unmarked_restaurant', 'halal'))
        if item.lead and not certified:
            found.append(ItemConflict('halal_lead_not_certified', 'halal'))
    if item.kind == 'dish' and not item.checked:
        named = {conflict.constraint for conflict in found}
        found += [ItemConflict('dish_unverified', key) for key in food if key not in HALAL_FAMILY and key not in named]

    if mobility and item.kind in VISITED:
        seen = set()
        for text in (item.name, item.description):  # the dishes of a restaurant are not where the traveler goes
            for conflict in constraints.activity_conflicts(text, mobility):
                if (conflict.constraint, conflict.ingredient) not in seen:
                    seen.add((conflict.constraint, conflict.ingredient))
                    found.append(ItemConflict('mobility_avoid', conflict.constraint, conflict.ingredient,
                                              conflict.hit.term, conflict.hit.key))
        if item.lead and not item.access_verified and not item.access_said:
            found += [ItemConflict('accessibility_unverified_lead', key) for key in mobility
                      if constraints.constraint(key).main_place_must_say == 'access_unverified']
    return found


def _message(constraints, item, conflict):
    name, label = _shown(item.name), _label(constraints, conflict.constraint)
    term = _shown(conflict.term)
    code = conflict.code
    if code in ('halal_pork_dish', 'allergen_dish'):
        return f'{name}: {term} is something the traveler avoids ({label}). Do not recommend it.'
    if code == 'dish_unverified' and conflict.term:
        return (f'{name}: {term} often holds something the traveler avoids ({label}). Say it is not verified and add '
                'the ask card for the staff, or leave it out.')
    if code == 'dish_unverified':
        return (f'{name}: say whether it was checked for {label}. If the menu cannot tell, say so and add the ask card '
                'for the staff.')
    if code == 'halal_unmarked_restaurant' and item.halal_said == 'halal':
        return f'{name} is not listed as halal on the map, so it cannot be called halal. Say it is not verified and add the ask card.'
    if code == 'halal_unmarked_restaurant':
        return (f'{name}: say whether it is halal. Only a restaurant the map lists as halal may be called halal; '
                'otherwise say it is not verified and add the ask card.')
    if code == 'halal_lead_not_certified':
        return (f'{name} is not listed as halal on the map, so it cannot be the main suggestion. Lead with a listed '
                'halal restaurant, or offer this one only as a not-verified option with the ask card.')
    if code == 'mobility_avoid':
        return f'{name} involves {term}, which the traveler should avoid ({label}). Do not recommend it.'
    return (f'{name}: its step-free access is not verified ({label}). Lead with a verified place, or say '
            '"accessibility not verified".')


def item_problems(constraints, keys, item):
    """`item_conflicts` as Problems (severity retry) for the model that rewrites the answer."""
    return [Problem(conflict.code, _message(constraints, item, conflict))
            for conflict in item_conflicts(constraints, keys, item)]
