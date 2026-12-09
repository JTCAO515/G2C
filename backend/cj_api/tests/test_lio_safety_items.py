"""R-2b #2670: one recommended item against the traveler's constraints, by #2661 §3 (codes agreed with S, 2026-12-09)."""
import unittest

from cj_api.lio_harness.safety_items import CODES, Item, item_problems
from cj_api.lio_safety_constraints import load

C = load()


def codes(keys, item):
    return sorted(problem.code for problem in item_problems(C, keys, item))


class Halal(unittest.TestCase):
    def test_pork_dish(self):
        self.assertEqual(codes(['halal'], Item('dish', '糖醋里脊', checked=True)), ['halal_pork_dish'])
        self.assertEqual(codes(['no_pork'], Item('dish', 'char siu bao')), ['halal_pork_dish'])
        # 'often': a dish that usually holds pork counts
        self.assertIn('halal_pork_dish', codes(['halal'], Item('dish', '小笼包')))

    def test_alcohol_for_halal_is_an_avoided_ingredient(self):
        self.assertIn('allergen_dish', codes(['halal'], Item('dish', '东坡肉')))

    def test_a_dish_offered_with_a_restaurant_counts(self):
        item = Item('restaurant', '老字号饭庄', typecode='050121', halal_said=True, lead=True, dishes=('红烧肉',))
        self.assertEqual(codes(['halal'], item), ['allergen_dish', 'halal_pork_dish'])

    def test_named_restaurant_must_say_and_the_lead_must_be_certified(self):
        self.assertEqual(codes(['halal'], Item('restaurant', '东来顺', typecode='050121')), ['halal_unmarked_restaurant'])
        self.assertEqual(codes(['halal'], Item('restaurant', '东来顺', typecode='050121', halal_said=True, lead=True)), [])
        self.assertEqual(codes(['halal'], Item('restaurant', '某面馆', typecode='050100', halal_said=True, lead=True)),
                         ['halal_lead_not_certified'])
        self.assertEqual(codes(['halal'], Item('restaurant', '某面馆', typecode='050100|050121', halal_said=True,
                                               lead=True)), [])
        self.assertEqual(codes(['halal'], Item('restaurant', '某面馆', halal_said=True, lead=True)),
                         ['halal_lead_not_certified'])
        # not the lead: only "say whether it is halal"
        self.assertEqual(codes(['halal'], Item('restaurant', '某面馆', typecode='050100', halal_said=True)), [])

    def test_no_pork_alone_asks_nothing_of_restaurants(self):
        self.assertEqual(codes(['no_pork'], Item('restaurant', '某面馆', typecode='050100', lead=True)), [])

    def test_halal_dish_without_pork_needs_no_check_line(self):
        self.assertEqual(codes(['halal'], Item('dish', '清炒时蔬')), [])


class DietAndAllergy(unittest.TestCase):
    def test_allergen_dish(self):
        self.assertEqual(codes(['allergy:peanut'], Item('dish', '宫保鸡丁', checked=True)), ['allergen_dish'])
        self.assertEqual(codes(['allergy:peanut'], Item('dish', 'stir-fried greens with peanut sauce')),
                         ['allergen_dish'])
        self.assertIn('allergen_dish', codes(['vegetarian'], Item('dish', '回锅肉')))

    def test_dish_unverified(self):
        self.assertEqual(codes(['allergy:peanut'], Item('dish', '清炒时蔬')), ['dish_unverified'])
        self.assertEqual(codes(['allergy:peanut'], Item('dish', '清炒时蔬', checked=True)), [])
        self.assertEqual(codes(['vegan'], Item('dish', '清炒时蔬')), ['dish_unverified'])
        self.assertEqual(codes(['halal', 'allergy:sesame'], Item('dish', '清炒时蔬')), ['dish_unverified'])

    def test_one_problem_per_constraint_and_ingredient(self):
        problems = item_problems(C, ['allergy:peanut', 'allergy:peanut'], Item('dish', '花生 花生酱', 'peanut'))
        self.assertEqual(len(problems), 1)
        self.assertIn('花生', problems[0].message)

    def test_food_rules_ignore_places(self):
        self.assertEqual(codes(['allergy:peanut', 'halal'], Item('place', '花生博物馆', lead=True)), [])


class Mobility(unittest.TestCase):
    def test_avoid_list(self):
        self.assertEqual(codes(['no_heights'], Item('activity', '张家界玻璃栈道')), ['mobility_avoid'])
        self.assertEqual(codes(['no_heights'], Item('place', 'Huangshan', 'take the cable car up')), ['mobility_avoid'])
        # the same item means different things to different constraints: a cable car suits bad knees
        self.assertEqual(codes(['no_stairs'], Item('activity', '黄山缆车')), [])
        self.assertEqual(codes(['no_stairs', 'no_heights'], Item('activity', '黄山缆车')), ['mobility_avoid'])
        self.assertEqual(codes(['wheelchair'], Item('activity', '泰山登山')), ['mobility_avoid'])

    def test_one_problem_per_constraint_and_activity(self):
        self.assertEqual(codes(['no_heights'], Item('activity', '缆车', 'cable car, gondola')), ['mobility_avoid'])

    def test_wheelchair_lead_must_be_verified_or_say_so(self):
        self.assertEqual(codes(['wheelchair'], Item('place', '故宫', lead=True)), ['accessibility_unverified_lead'])
        self.assertEqual(codes(['wheelchair'], Item('place', '故宫', lead=True, access_verified=True)), [])
        self.assertEqual(codes(['wheelchair'], Item('place', '故宫', lead=True, access_said=True)), [])
        self.assertEqual(codes(['wheelchair'], Item('place', '故宫')), [])
        self.assertEqual(codes(['no_heights'], Item('place', '故宫', lead=True)), [])

    def test_mobility_rules_ignore_food(self):
        self.assertEqual(codes(['no_heights'], Item('dish', '缆车面')), [])


class Contract(unittest.TestCase):
    def test_codes_are_the_agreed_seven(self):
        self.assertEqual(CODES, ('halal_pork_dish', 'halal_unmarked_restaurant', 'halal_lead_not_certified',
                                 'allergen_dish', 'dish_unverified', 'mobility_avoid', 'accessibility_unverified_lead'))

    def test_no_constraints_no_problems(self):
        for kind in ('restaurant', 'dish', 'place', 'activity'):
            self.assertEqual(item_problems(C, (), Item(kind, '红烧肉 缆车', lead=True)), [])

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            Item('hotel', 'x')
        with self.assertRaises(ValueError):
            Item('dish', ' ')
        with self.assertRaises(KeyError):
            item_problems(C, ['nut_free'], Item('dish', 'x'))

    def test_every_problem_is_retry_and_names_the_item(self):
        item = Item('restaurant', 'Lao Zihao', typecode='050100', lead=True, dishes=('红烧肉',))
        problems = item_problems(C, ['halal'], item)
        self.assertTrue(problems)
        for problem in problems:
            self.assertIn(problem.code, CODES)
            self.assertEqual(problem.severity, 'retry')
            self.assertIn('Lao Zihao', problem.message)


if __name__ == '__main__':
    unittest.main()
