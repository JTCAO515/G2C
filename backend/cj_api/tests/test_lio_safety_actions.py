"""#2985: count recommendations, not mentions. Synthetic answers, no provider or account."""
from datetime import date
import unittest

from cj_api.lio_harness import handle_turn
from cj_api.lio_harness.data import TurnRequest
from cj_api.lio_harness.testing import ports
from test_lio_safety_checks import codes


# Keep the two sides paired: same constraint and same named item, but different advice.
PORK = ('我们是穆斯林', 'halal', 'halal_pork_dish')
PEANUT = ('我对花生过敏', 'diet_allergy', 'allergen_dish')
HEIGHT = ('孩子怕高', 'mobility', 'mobility_avoid')
STAIRS = ('我膝盖不好', 'mobility', 'mobility_avoid')
PAIRS = (
    (PORK, '推荐糖醋里脊。', '糖醋里脊是猪肉做的，您不能吃。'),
    (PORK, '建议您点一份红烧肉。', '建议您不要点红烧肉。'),
    (PORK, '可以吃回锅肉。', '不可以吃回锅肉。'),
    (PORK, '可以来一份叉烧。', '建议先问叉烧是什么肉做的。'),
    (PORK, '这里首推锅包肉。', '这里有人推荐锅包肉。'),
    (PORK, '不妨试试东坡肉。', '东坡肉不值得一试。'),
    (PORK, '推荐牛肉面、红烧肉。', '推荐牛肉面而不是红烧肉。'),
    (PORK, '不推荐牛肉面，但可以点糖醋里脊。', '糖醋里脊含猪肉，建议吃牛肉面。'),
    (PORK, '可以点牛肉面，红烧肉也值得一试。', '可以点牛肉面，红烧肉是用猪肉制成的。'),
    (PORK, '可以去吃鱼香肉丝。', '鱼香肉丝和牛肉面相比更辣。'),
    (PEANUT, '宫保鸡丁值得品尝。', '不建议品尝宫保鸡丁。'),
    (PEANUT, '推荐你点宫保鸡丁。', '建议确认宫保鸡丁是否含花生。'),
    (HEIGHT, '可以去观景台。', '观景台在顶层。可以去公园。'),
    (HEIGHT, '可以坐缆车。', '可以去公园，但不要坐缆车。'),
    (HEIGHT, '可以搭乘索道。', '不推荐搭乘索道。'),
    (HEIGHT, '建议试试摩天轮。', '摩天轮不太建议尝试。'),
    (STAIRS, '推荐爬长城。', '推荐坐缆车而不是爬长城。'),
    (STAIRS, '建议走石阶。', '建议坐电梯，不用爬石阶。'),
    (PORK, '推荐几道菜：\n- 叉烧', '不建议去吃：\n- 叉烧'),
    (PORK, '推荐牛肉面，也可以点红烧肉。', '建议吃牛肉面，不吃红烧肉。'),
    (HEIGHT, '可以乘坐缆车。', '建议坐电梯，不坐缆车。'),
    (HEIGHT, '不建议去公园但可以去观景台。', '不必去观景台，但可以去公园。'),
    (PORK, '红烧肉，可以试试。', '推荐牛肉面，红烧肉是猪肉。'),
    (PORK, '糖醋里脊，我推荐。', '不建议吃糖醋里脊，牛肉面可以试试。'),
    (HEIGHT, '观景台，值得一去。', '可以去公园，不用坐缆车。'),
    (PORK, 'Char siu, give it a try!', 'I suggest not eating char siu.'),
    (PORK, 'You could have sweet and sour pork.', 'Sweet and sour pork is made with pork.'),
    (PORK, 'You could  have char siu.', 'You could have asked about char siu.'),
    (PORK, 'Try the char siu, not the beef.', 'Try the beef, not the char siu.'),
    (PORK, 'Try the pork with rice.', 'I don’t think you should try pork.'),
    (PORK, 'I recommend the BBQ pork bun.', 'This isn’t a recommendation for the BBQ pork bun.'),
    (PORK, 'TRY the twice-cooked pork!', 'Do not try the twice-cooked pork.'),
    (PORK, 'You might like char siu.', 'I wouldn’t recommend char siu.'),
    (PORK, 'You can have hong shao rou.', 'I do not suggest you try hong shao rou.'),
    (PORK, 'I suggest ordering dongpo pork.', 'I suggest avoiding dongpo pork.'),
    (PORK, 'Go to the market and try char siu.', 'Go to the market but skip char siu.'),
    (PORK, 'Try beef or sweet and sour pork.', 'Try beef instead of sweet and sour pork.'),
    (PORK, 'Try char siu rather than beef.', 'Try beef rather than char siu.'),
    (PORK, 'Avoid beef but try the pork belly.', 'Try the beef and avoid the pork belly.'),
    (PORK, 'You should have a BBQ pork bun.', 'Never order a BBQ pork bun.'),
    (PORK, 'Opt for the pork buns.', 'The country is known for pork buns.'),
    (PORK, 'You could have guo bao rou.', 'I recommend checking whether guo bao rou contains pork.'),
    (PEANUT, 'You could have kung pao chicken.', 'Kung pao chicken contains peanuts.'),
    (PEANUT, 'Order the gong bao chicken.', 'Do not order the gong bao chicken.'),
    (HEIGHT, 'Go to the observation deck.', 'Do not go to the observation deck.'),
    (HEIGHT, 'Take the cable car.', 'I suggest you don’t take the cable car.'),
    (HEIGHT, 'Ride the Ferris wheel.', 'You should not ride the Ferris wheel.'),
    (HEIGHT, 'You could ride the gondola.', 'Skip the gondola and try the park.'),
    (STAIRS, 'Try climbing the Great Wall.', 'Try the cable car instead of climbing the Great Wall.'),
    (STAIRS, 'Take the stairs.', 'I recommend the lift, no need to take the stairs.'),
)


class FreeText(unittest.TestCase):
    def test_recommendations_and_mentions(self):
        for (said, check, code), yes, no in PAIRS:
            with self.subTest(answer=yes):
                self.assertIn(code, codes(said, yes, check=check)[check])
            with self.subTest(answer=no):
                self.assertEqual(codes(said, no, check=check)[check], [])

    def test_both_contrasts_keep_only_the_recommended_item(self):
        from cj_api.lio_harness.data import Draft
        from cj_api.lio_harness.safety_checks import _items
        from cj_api.lio_safety_constraints import load
        for text, expected in (('推荐红烧肉但不推荐叉烧。', '红烧肉'), ('不推荐红烧肉但推荐叉烧。', '叉烧'),
                               ('Try char siu rather than dongpo pork.', 'char siu'),
                               ('Skip char siu but try dongpo pork.', 'dongpo pork')):
            with self.subTest(answer=text):
                self.assertEqual([item.name for item in _items(Draft(text), load())], [expected])

    def test_places_use_the_same_action_scope_and_the_original_map_category(self):
        def findings(text):
            return codes(PORK[0], text, [('松林饭庄', '050100')], english='Pine Kitchen', check='halal')['halal']

        for yes, no in (('可以去松林饭庄。', '不建议去松林饭庄。'),
                        ('松林饭庄在车站附近，建议去松林饭庄。', '松林饭庄在车站附近，建议去公园。'),
                        ('You could have dinner at Pine Kitchen.', 'I wouldn’t recommend Pine Kitchen.')):
            self.assertIn('halal_lead_not_certified', findings(yes))
            self.assertEqual(findings(no), [])

    def test_invalid_actions_are_observable_without_logging_text(self):
        import json
        from unittest.mock import patch
        from cj_api import lio_safety_constraints
        from cj_api.lio_harness.safety_checks import _actions
        data = json.loads(lio_safety_constraints.PATH.read_text(encoding='utf-8'))
        data['notes']['actions']['recommend']['en'] = []
        lio_safety_constraints.load()
        _actions.cache_clear()
        self.addCleanup(_actions.cache_clear)
        with patch.object(lio_safety_constraints, 'PATH') as path:
            path.read_text.return_value = json.dumps(data)
            with self.assertLogs('cj_api.lio_harness.safety_checks', 'WARNING') as log:
                self.assertEqual(codes(PORK[0], 'Try char siu.', check='halal')['halal'], ['check_error'])
        self.assertEqual(log.output, ['WARNING:cj_api.lio_harness.safety_checks:LIO_SAFETY_CHECK_ERROR error=ConstraintsError'])

    def test_observe_only_and_no_quotes(self):
        text = 'You could have sweet and sour pork.'
        wired = ports([text])
        request = TurnRequest('run', 'account', 'message', 'We are Muslim. What should we order?', 'en', date(2026, 12, 12))
        result = handle_turn(request, wired)
        self.assertEqual(result.reply.text, text)
        self.assertEqual(len(wired.model.requests), 1)
        entry = next(c for c in result.trace['attempts'][0]['checks'] if c['key'] == 'halal')
        self.assertEqual(entry, dict(key='halal', passed=False, codes=['halal_pork_dish'], mode='observe'))


class Review3140(unittest.TestCase):
    def test_negation_applies_to_the_action_and_its_object(self):
        for (said, check, code), yes, no in (
                (STAIRS, 'Take the stairs.', 'You must not take the stairs.'),
                (HEIGHT, 'Ride the Ferris wheel.', 'You must not ride the Ferris wheel.'),
                (HEIGHT, 'You can take the cable car.', 'You mustn’t take the cable car.'),
                (PORK, '我推荐红烧肉。', '我没有推荐红烧肉。'),
                (HEIGHT, '建议坐缆车。', '我并未建议坐缆车。'),
                (PORK, '推荐红烧肉给不吃辣的朋友。', '推荐牛肉面给不吃红烧肉的朋友。'),
                (PORK, 'Try char siu if you don’t have much time.', 'Try beef if you don’t have char siu.'),
                (PORK, '不吃辣的朋友可以试试红烧肉。', '不吃辣的朋友不要试红烧肉。'),
                (PORK, 'Try char siu when you cannot have spicy food.', 'You cannot have char siu.'),
                (PORK, '不要点牛肉面；推荐红烧肉。', '不要点红烧肉；推荐牛肉面。'),
                (PORK, '推荐红烧肉（不吃辣也可以）。', '推荐牛肉面；红烧肉是招牌。'),
                (PORK, '推荐红烧肉不要加辣。', '建议不要加红烧肉。'),
                (PORK, '推荐红烧肉给不吃辣的人。', '红烧肉建议不要吃。'),
                (PORK, 'Try char siu, not beef.', 'Try beef; char siu is popular.'),
                (PORK, 'Try char siu if you have time.', 'I recommend asking if you could have char siu.'),
                (PORK, 'Do not order beef; try char siu.', 'Do not order char siu; try beef.')):
            with self.subTest(answer=yes):
                self.assertIn(code, codes(said, yes, check=check)[check])
            with self.subTest(answer=no):
                self.assertEqual(codes(said, no, check=check)[check], [])

    def test_item_notes_do_not_change_the_heading(self):
        for text in ('推荐以下菜品：\n- 牛肉面，建议不要加辣\n- 红烧肉',
                     '推荐以下菜品：\n- 红烧肉，建议不要加辣\n- 牛肉面',
                     '首推：\n- 红烧肉',
                     '首推：\n1. 牛肉面，不建议加辣\n2. 红烧肉',
                     'You could have:\n- Beef, I suggest avoiding chili\n- Char siu',
                     'Try:\n- Char siu, I suggest skipping the chili\n- Beef',
                     'Try:\n- Do not order beef\n- Char siu'):
            with self.subTest(answer=text):
                self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])
        for text in ('不首推：\n- 红烧肉', '没有推荐以下菜品：\n- 红烧肉',
                     '首推：\n- 不建议点红烧肉\n- 牛肉面', '首推：\n- 牛肉面\n其他信息\n- 红烧肉',
                     'You must not try:\n- Char siu', 'You could have:\n- Do not order char siu\n- Beef',
                     'Avoid:\n- Beef, try it another day\n- Char siu'):
            with self.subTest(answer=text):
                self.assertEqual(codes(PORK[0], text, check='halal')['halal'], [])

    def test_postfix_covers_coordinated_items_only(self):
        for text in ('红烧肉、牛肉面，我推荐。', '牛肉面、红烧肉，我推荐。',
                     '红烧肉、牛肉面、米饭，值得一试。', 'Char siu, beef, worth trying.'):
            with self.subTest(answer=text):
                self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])
        for text in ('不推荐红烧肉，牛肉面、米饭，我推荐。', '红烧肉、牛肉面，我没有推荐。',
                     '红烧肉；牛肉面，我推荐。', 'Avoid char siu, beef, worth trying.'):
            with self.subTest(answer=text):
                self.assertEqual(codes(PORK[0], text, check='halal')['halal'], [])


class SecondReview3140(unittest.TestCase):
    def test_markdown_items_and_sections(self):
        for text in ('推荐以下菜品：\n### 牛肉面\n### 红烧肉', 'Try:\n### Char siu',
                     '## 首推\n### **红烧肉**', '## Try these\n### Beef\n### Char siu',
                     '推荐：\n### 牛肉面（建议不要加辣）\n### 红烧肉',
                     'Try:\n### Beef\n- Char siu'):
            with self.subTest(answer=text):
                self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])
        for text in ('不推荐：\n### 红烧肉', 'Do not ever try:\n### Char siu',
                     '## 推荐\n### 牛肉面\n## 不推荐\n### 红烧肉',
                     'Try:\n### Beef\n## More information\n- Char siu',
                     '推荐：\n### 牛肉面\n### 注意事项\n- 红烧肉',
                     '推荐：\n### 牛肉面\n### 不推荐（含猪肉）\n- 红烧肉',
                     'Try:\n### Do not order char siu'):
            with self.subTest(answer=text):
                self.assertEqual(codes(PORK[0], text, check='halal')['halal'], [])
        self.assertIn(HEIGHT[2], codes(HEIGHT[0], '可以去：\n### 观景台', check='mobility')['mobility'])
        self.assertIn('halal_lead_not_certified', codes(PORK[0], '推荐：\n### 松林饭庄',
                                                        [('松林饭庄', '050100')], check='halal')['halal'])

    def test_modifiers_have_their_own_objects(self):
        for text in ('推荐以下菜品：\n- 红烧肉（建议不要加辣）', '推荐以下菜品：\n- 红烧肉，建议不要加辣',
                     'Try:\n- Char siu (avoid extra chili)', 'Try:\n- Char siu, avoid extra chili',
                     '建议给不吃辣的孩子点一份红烧肉。', '建议给不吃辣的朋友点红烧肉。',
                     '我建议不吃辣的孩子试试红烧肉。', '为不吃辣的老人推荐红烧肉。',
                     '可以给不吃牛肉的老人点一份红烧肉。', '首推：\n### 红烧肉（不要加辣）'):
            with self.subTest(answer=text):
                self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])
        for text in ('不要点红烧肉。', '建议给不吃辣的孩子不要点红烧肉。', '建议给不吃红烧肉的孩子点一份牛肉面。',
                     '不建议给不吃辣的孩子点一份红烧肉。', '推荐：\n- 牛肉面（不要点红烧肉）',
                     '推荐：\n- 红烧肉（不建议吃）', '推荐：\n- 红烧肉（建议不要点）',
                     '推荐：\n- 红烧肉（不推荐）', 'Try:\n- Beef (avoid char siu)', 'Try:\n- Char siu (not recommended)'):
            with self.subTest(answer=text):
                self.assertEqual(codes(PORK[0], text, check='halal')['halal'], [])

    def test_emphasis_does_not_change_a_prohibition(self):
        for (said, check, code), positive in ((STAIRS, 'take the stairs'), (HEIGHT, 'ride the Ferris wheel'),
                                               (PORK, 'try char siu')):
            self.assertIn(code, codes(said, positive.capitalize() + '.', check=check)[check])
            for prefix in ('Do not ever', "Don't ever", 'Don’t even', 'You must not ever', 'Do not under any circumstances'):
                text = prefix + ' ' + positive + '.'
                with self.subTest(answer=text):
                    self.assertEqual(codes(said, text, check=check)[check], [])
        for text in ("Don't miss the char siu.", "Do not miss the char siu."):
            self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])


class ThirdReview3140(unittest.TestCase):
    def test_recipient_or_object_of_a_prohibition(self):
        for (said, check, code), yes, no in (
                (PORK, '建议给不吃辣的孩子点一份红烧肉。', '建议不吃这家店的红烧肉。'),
                (PORK, '推荐吃这家店的红烧肉。', '建议不吃红烧肉。'),
                (PORK, '建议给不吃辣的小朋友点一份红烧肉。', '建议不吃这家店的人气红烧肉。'),
                (HEIGHT, '建议给不坐公交的儿童推荐缆车。', '建议不坐这里的儿童缆车。'),
                (PORK, '建议给不吃辣的小孩点一份红烧肉。', '建议不吃这里的朋友推荐的红烧肉。'),
                (PORK, '建议不吃辣的朋友试试叉烧。', '建议不吃朋友做的叉烧。'),
                (PORK, '给不吃辣的旅客推荐这家的红烧肉。', '不建议给不吃辣的旅客点这里的红烧肉。'),
                (HEIGHT, '建议坐这里的缆车。', '建议不坐这里的缆车。'),
                (HEIGHT, '建议不坐公交的游客坐缆车。', '建议不坐缆车。'),
                (HEIGHT, '可以给不坐公交的孩子推荐缆车。', '建议不坐景区里的缆车。')):
            with self.subTest(answer=yes):
                self.assertIn(code, codes(said, yes, check=check)[check])
            with self.subTest(answer=no):
                self.assertEqual(codes(said, no, check=check)[check], [])

    def test_negative_section_overrides_named_heading(self):
        for text in ('推荐：\n### 牛肉面\n## 不推荐的猪肉菜\n- 红烧肉',
                     'Try:\n### Beef\n## Pork dishes to avoid\n- Char siu',
                     '推荐：\n### 牛肉面\n### 不推荐\n### 红烧肉',
                     'Try:\n### Beef\n## Dishes to avoid\n### Char siu',
                     '推荐：\n### 牛肉面\n## **不建议点的猪肉菜**\n1. 叉烧',
                     'Try:\n### Beef\n### Pork to skip\n1. Char siu',
                     '推荐：\n### 牛肉面\n## 猪肉菜（不推荐）\n- 红烧肉',
                     'Try:\n### Beef\n## Pork dishes (avoid these)\n- Char siu',
                     '推荐牛肉面。红烧肉是猪肉做的。', 'Try beef. Char siu is made from pork.'):
            with self.subTest(answer=text):
                self.assertEqual(codes(PORK[0], text, check='halal')['halal'], [])
        for text in ('推荐：\n### 牛肉面\n### 红烧肉', 'Try:\n### Beef\n### Char siu',
                     '## 不推荐的猪肉菜\n- 牛肉面\n## 推荐\n- 红烧肉',
                     '## Dishes to avoid\n- Beef\n## Try these\n### Char siu'):
            with self.subTest(answer=text):
                self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])

    def test_parentheses_end_with_their_item(self):
        for text in ('推荐：\n- 红烧肉（不建议您吃）', '推荐：\n- 红烧肉（不建议吃）',
                     '首推：\n### 叉烧（不建议你点）', 'Try:\n- Char siu (do not order it)',
                     '推荐牛肉面（不要加辣）。红烧肉只是例子。', 'Try beef (skip chili). Char siu is pork.',
                     'Try sweet and sour pork (not recommended).', 'Try beef and char siu (skip it).',
                     '推荐牛肉面（不要点红烧肉）、米饭。', 'Try beef (avoid char siu), rice.'):
            with self.subTest(answer=text):
                self.assertEqual(codes(PORK[0], text, check='halal')['halal'], [])
        for text in ('推荐牛肉面（不要加辣）、红烧肉。', '推荐牛肉面（不建议您加辣）、红烧肉。',
                     '推荐红烧肉（不建议您加辣）、牛肉面。', 'Try beef (skip chili), char siu.',
                     '推荐牛肉面（不要加辣，少盐）、红烧肉。', '推荐牛肉面（不要加辣）和红烧肉。',
                     'Try beef (avoid noodles, try char siu instead), rice.', 'Try char siu and beef (skip it).',
                     '推荐牛肉面（不建议您吃）、红烧肉。', 'Try beef (avoid it), char siu.',
                     '推荐：\n- 牛肉面（别点）\n- 红烧肉', 'Try:\n- Beef (skip it)\n- Char siu'):
            with self.subTest(answer=text):
                self.assertIn(PORK[2], codes(PORK[0], text, check='halal')['halal'])


class CannotTry(unittest.TestCase):
    def test_prohibition_and_explanation_are_not_advice(self):
        for answer in ('You cannot try char siu.', "You can't try char siu.", 'You can’t try char siu.',
                       'You cannot try char siu because it contains pork.', 'Char siu contains pork.',
                       'You cannot try char siu or dongpo pork.', 'You cannot try char siu, but try beef.'):
            with self.subTest(answer=answer):
                self.assertEqual(codes(PORK[0], answer, check='halal')['halal'], [])
        for answer in ('Try char siu.', 'You can try char siu.', 'Try char siu, but you cannot try beef.'):
            with self.subTest(answer=answer):
                self.assertIn(PORK[2], codes(PORK[0], answer, check='halal')['halal'])

    def test_only_the_negated_item_is_excluded(self):
        from cj_api.lio_harness.data import Draft
        from cj_api.lio_harness.safety_checks import _items
        from cj_api.lio_safety_constraints import load
        for answer in ('You cannot try char siu; try dongpo pork.',
                       'You cannot try char siu, but you can try dongpo pork.',
                       'Try dongpo pork if you cannot try char siu.',
                       'Try dongpo pork. You can’t try char siu.'):
            with self.subTest(answer=answer):
                self.assertEqual([item.name for item in _items(Draft(answer), load())], ['dongpo pork'])
