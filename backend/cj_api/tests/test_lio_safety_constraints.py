"""S-3 of #2661: the constraints file and its reader (what each diet, allergy and mobility constraint rules out)."""
import json
import unittest

from cj_api import lio_safety_constraints as sc

RAW = sc.PATH.read_text(encoding='utf-8')
C = sc.load()


def dishes(text):
    return [hit.key for hit in C.scan_food(text)[0]]


def words(text):
    return [hit.key for hit in C.scan_food(text)[1]]


def conflicts(text, *keys):
    return {(c.constraint, c.ingredient, c.level, c.hit.key) for c in C.food_conflicts(text, keys)}


class TheFile(unittest.TestCase):
    def test_reads_and_names_every_constraint_of_the_plan(self):
        self.assertEqual(C.version, sc.VERSION)
        for key in ('halal', 'no_pork', 'vegetarian', 'vegan', 'allergy:peanut', 'allergy:shellfish', 'allergy:egg',
                    'allergy:dairy', 'allergy:wheat', 'allergy:sesame', 'no_stairs', 'wheelchair', 'no_heights',
                    'pregnant', 'infant'):
            self.assertIn(key, C.keys)
        self.assertEqual(C.constraint('halal').avoid_ingredients, {'pork', 'alcohol'})
        self.assertEqual(C.constraint('halal').certified_typecodes, {'050121'})
        self.assertEqual(C.constraint('halal').named_restaurant_must_say, 'halal_status')
        self.assertEqual(C.constraint('vegetarian').avoid_ingredients, {'pork', 'beef', 'lamb', 'poultry', 'fish', 'shellfish'})
        self.assertEqual(C.constraint('vegan').avoid_ingredients, {'pork', 'beef', 'lamb', 'poultry', 'fish', 'shellfish', 'egg', 'dairy'})
        self.assertEqual(C.constraint('wheelchair').main_place_must_say, 'access_unverified')

    def test_the_same_ride_means_different_things(self):
        # A cable car spares a bad knee the climb; for a child afraid of heights it is the thing to avoid.
        self.assertIn('cable_car', C.constraint('no_stairs').suits)
        self.assertNotIn('cable_car', C.constraint('no_stairs').avoid_activities)
        self.assertIn('cable_car', C.constraint('no_heights').avoid_activities)

    def test_loaded_once(self):
        self.assertIs(sc.load(), sc.load())


class Food(unittest.TestCase):
    def test_pork_dishes_a_halal_family_must_not_be_told_to_order(self):
        for dish in ('糖醋里脊', '红烧肉', '回锅肉', '叉烧', '东坡肉', '锅包肉', '鱼香肉丝', '狮子头', 'sweet and sour pork',
                     'Twice-cooked pork', 'char siu'):
            self.assertIn(('halal', 'pork', 'contains', dishes(dish)[0]), conflicts('推荐 ' + dish, 'halal'), dish)

    def test_often_pork_is_its_own_level(self):
        self.assertEqual(conflicts('可以吃小笼包', 'halal'), {('halal', 'pork', 'often', '小笼包')})
        self.assertEqual(conflicts('Try the soup dumplings', 'no_pork'), {('no_pork', 'pork', 'often', '小笼包')})

    def test_dish_names_are_not_read_as_their_words(self):
        self.assertEqual(dishes('fish-fragrant pork'), ['鱼香肉丝'])
        self.assertEqual(words('fish-fragrant pork'), [])  # no fish in it
        self.assertEqual(conflicts('Try the fish fragrant pork', 'allergy:fish'), set())
        self.assertEqual(conflicts('桂林米粉很有名', 'allergy:wheat'), set())  # rice, not wheat
        self.assertEqual(conflicts('rice noodles', 'allergy:wheat'), set())

    def test_longest_word_wins_and_shared_words_count_for_both(self):
        self.assertEqual(words('add soy sauce'), ['soy', 'wheat'])
        self.assertEqual(words('花生酱'), ['peanut'])

    def test_english_words_only_whole(self):
        self.assertEqual(words('Shanghai and Hamburg'), [])
        self.assertEqual(words('a slice of ham'), ['pork'])
        self.assertEqual(words('PORK buns'), ['pork'])

    def test_normalised_before_matching(self):
        self.assertEqual(dishes('糖​醋里脊'), ['糖醋里脊'])
        self.assertEqual(words('ＰＯＲＫ'), ['pork'])

    def test_allergies(self):
        self.assertEqual(conflicts('宫保鸡丁', 'allergy:peanut'), {('allergy:peanut', 'peanut', 'contains', '宫保鸡丁')})
        self.assertEqual(conflicts('担担面', 'allergy:peanut'), {('allergy:peanut', 'peanut', 'often', '担担面')})
        self.assertEqual(conflicts('虾饺和蚝油生菜', 'allergy:shellfish'),
                         {('allergy:shellfish', 'shellfish', 'contains', '虾饺'), ('allergy:shellfish', 'shellfish', 'contains', '蚝油生菜')})
        self.assertEqual(conflicts('a peanut sauce', 'allergy:peanut'), {('allergy:peanut', 'peanut', 'named', 'peanut')})

    def test_mobility_keys_give_no_food_conflicts(self):
        self.assertEqual(conflicts('糖醋里脊', 'wheelchair'), set())


class Activities(unittest.TestCase):
    def found(self, text, *keys):
        return {(c.constraint, c.ingredient) for c in C.activity_conflicts(text, keys)}

    def test_heights(self):
        self.assertEqual(self.found('可以坐缆车上去，再去观景台和玻璃栈道', 'no_heights'),
                         {('no_heights', 'cable_car'), ('no_heights', 'observation_deck'), ('no_heights', 'glass_walkway')})
        self.assertEqual(self.found('take the cable car up', 'no_stairs'), set())

    def test_wheelchair(self):
        self.assertEqual(self.found('爬山要走很多台阶', 'wheelchair'), {('wheelchair', 'mountain_climb'), ('wheelchair', 'long_stairs')})
        self.assertEqual(self.found('next steps: book a taxi', 'wheelchair'), set())

    def test_diet_keys_give_no_activity_conflicts(self):
        self.assertEqual(self.found('爬山', 'halal'), set())


class Typecodes(unittest.TestCase):
    def test_only_the_halal_category_is_certified(self):
        self.assertTrue(C.certified('050121', 'halal'))
        self.assertTrue(C.certified('050115|050121', 'halal'))
        self.assertFalse(C.certified('050100', 'halal'))
        self.assertFalse(C.certified(None, 'halal'))
        self.assertFalse(C.certified('050121', 'no_pork'))


class Refused(unittest.TestCase):
    def broken(self, change):
        data = json.loads(RAW)
        change(data)
        with self.assertRaises(sc.ConstraintsError):
            sc.parse(json.dumps(data, ensure_ascii=False))

    def test_unknown_references(self):
        self.broken(lambda d: d['dishes'][0]['contains'].append('unicorn'))
        self.broken(lambda d: d['constraints']['halal']['avoid_ingredients'].append('unicorn'))
        self.broken(lambda d: d['constraints']['wheelchair']['avoid_activities'].append('flying'))
        self.broken(lambda d: d['groups']['meat'].append('tofu'))

    def test_shape(self):
        self.broken(lambda d: d.update(version='safety-constraints.0'))
        self.broken(lambda d: d['dishes'].append(dict(d['dishes'][0])))  # a name used by two dishes
        self.broken(lambda d: d['constraints']['halal'].update(certified_typecodes=['5121']))
        self.broken(lambda d: d['constraints']['halal'].update(avoid_ingredients=[]))
        self.broken(lambda d: d['constraints']['no_stairs'].update(suits=['mountain_climb']))
        self.broken(lambda d: d['constraints']['allergy:egg'].update(kind='diet'))
        self.broken(lambda d: d['ingredients']['pork']['en'].append('Pork'))  # not normalised
        self.broken(lambda d: d['dishes'][0].update(often=['pork']))  # both contains and often

    def test_repeated_key(self):
        with self.assertRaises(sc.ConstraintsError):
            sc.parse(RAW.replace('"version": "safety-constraints.1",', '"version": "safety-constraints.1", "version": "x",'))


if __name__ == '__main__':
    unittest.main()
