"""#2633: a factual question inside an ongoing undated plan goes to the answer path, behind CJ_LIO_PLANNING_CONSULT_ANSWER."""
import os
import unittest
from unittest.mock import patch

from test_lio_planning_flow import answer, context, flow, original, run

SWITCH = 'CJ_LIO_PLANNING_CONSULT_ANSWER'


def preview(first, city, locale):
    """The first turn: an undated plan, discussed and held as plan_preview with authority plan (the -83 smoke turn 1)."""
    _, events, _, _ = run(flow(first, city=city, intent='plan', questions=()), first, locale=locale)
    stored = context(events)
    assert (stored['status'], stored['authority']) == ('plan_preview', 'plan'), stored
    for fact in stored['facts'].values():
        for source in fact['sources']:
            source['message_id'] = 'prior-0'
    return stored


def followup(first, stored, current, locale, *, days=None, intent='consult'):
    wire = flow(current, city=None, days=days, intent=intent, index=1, questions=(), reply='可以。')
    if days is None:
        wire['field_sources'] = []
    assert wire['planning_request_index'] == 0
    from cj_api.lio_city import CityReference
    cities = []
    with patch('cj_api.local_lio_national.CityReference', side_effect=lambda **c: cities.append(c) or CityReference(**c)):
        published, events, lookups, result = run(wire, current, locale=locale, previous=stored,
                                                 turns=(original(first), original(current)))
    return published, events, lookups, result, cities


CASES = (('去成都玩三天', '成都', '故宫需要提前预约吗？', 'zh'),
         ('Chengdu for three days', 'Chengdu', 'Do I need to book the Forbidden City in advance?', 'en'))


class PlanningConsult(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.pop(SWITCH, None)

    def tearDown(self):
        os.environ.pop(SWITCH, None)
        if self.saved is not None:
            os.environ[SWITCH] = self.saved

    def test_off_the_question_continues_the_plan_as_before(self):
        for first, city, current, locale in CASES:
            for value in (None, '0'):
                with self.subTest(locale=locale, value=value):
                    os.environ.pop(SWITCH, None)
                    if value is not None:
                        os.environ[SWITCH] = value
                    stored = preview(first, city, locale)
                    published, events, _, result, _ = followup(first, stored, current, locale)
                    self.assertEqual(published, [])
                    self.assertIsNotNone(result)
                    self.assertIn('第3天' if locale == 'zh' else 'Day 3', answer(events))
                    self.assertEqual(context(events)['status'], 'plan_preview')

    def test_on_the_question_goes_to_the_answer_path_and_the_plan_is_kept(self):
        os.environ[SWITCH] = '1'
        for first, city, current, locale in CASES:
            with self.subTest(locale=locale):
                stored = preview(first, city, locale)
                with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                    published, events, lookups, result, cities = followup(first, stored, current, locale)
                self.assertIsNone(result)                     # the worker's answer path writes the reply
                self.assertEqual((published, lookups, answer(events)), ([], [], ''))
                self.assertFalse(any(kind == 'discussion_input' for kind, _ in events))
                kept = context(events)
                self.assertEqual(kept['nonplanning_message_ids'], [*stored.get('nonplanning_message_ids', []), 'national-message'])
                self.assertEqual(dict(kept, nonplanning_message_ids=None), dict(stored, nonplanning_message_ids=None))
                self.assertEqual([c['adcode'] for c in cities], ['310000'])   # the plan's resolved city, no new lookup
                self.assertTrue(any('LIO_PLANNING_CONSULT_ANSWERED' in line and 'status=plan_preview' in line
                                    for line in logs.output))

    def test_on_a_turn_that_touches_the_plan_stays_in_the_plan_flow(self):
        os.environ[SWITCH] = '1'
        for first, city, current, locale, days in (
                ('去成都玩三天', '成都', '具体的行程呢', 'zh', None),
                ('去成都玩三天', '成都', '第二天能换成熊猫基地吗？', 'zh', None),
                ('去成都玩三天', '成都', '那门票要提前买吗？还有每天怎么安排比较好', 'zh', None),
                ('Chengdu for three days', 'Chengdu', 'Can you swap the museum for the panda base?', 'en', None),
                ('Chengdu for three days', 'Chengdu', 'Is the second day too busy?', 'en', None),
                ('Chengdu for three days', 'Chengdu', "What's the itinerary?", 'en', None),
                # The turn is the source of a planning field: the plan takes it, as before.
                ('去成都玩三天', '成都', '改为四天', 'zh', 4),
                ('去成都玩三天', '成都', '四天吧', 'zh', 4)):
            with self.subTest(current=current):
                stored = preview(first, city, locale)
                published, events, _, result, _ = followup(first, stored, current, locale, days=days)
                self.assertIsNotNone(result)
                self.assertEqual(context(events)['status'], 'plan_preview')
                self.assertNotIn('national-message', context(events).get('nonplanning_message_ids', []))

    def test_on_the_usual_ways_of_changing_a_plan_stay_in_the_plan_flow(self):
        # #2747 review P2-1: adding, dropping, swapping and pacing, said as questions the intake may call consult.
        os.environ[SWITCH] = '1'
        for current, locale in (('把故宫加进去', 'zh'), ('故宫不想去了', 'zh'), ('换一个景点吧', 'zh'), ('节奏慢一点', 'zh'),
                                ('能轻松一点吗', 'zh'), ('多留点时间吃美食', 'zh'), ('把故宫删了', 'zh'), ('不要故宫了', 'zh'),
                                ('也想看看熊猫', 'zh'), ('晚上能不能空出来', 'zh'),
                                ('Can we include the Summer Palace?', 'en'), ("Let's do the Great Wall instead", 'en'),
                                ("I don't want to go to the Great Wall", 'en'), ('Make it more relaxed', 'en'),
                                ("That's too tiring for my parents", 'en'), ('Could we fit in a cooking class?', 'en'),
                                ('Less walking please', 'en')):
            first, city = ('去成都玩三天', '成都') if locale == 'zh' else ('Chengdu for three days', 'Chengdu')
            with self.subTest(current=current):
                stored = preview(first, city, locale)
                _, events, _, result, _ = followup(first, stored, current, locale)
                self.assertIsNotNone(result)
                self.assertEqual(context(events)['status'], 'plan_preview')

    def test_on_a_plane_is_no_plan(self):
        os.environ[SWITCH] = '1'
        first, city = 'Chengdu for three days', 'Chengdu'
        for current in ("Can I take a plane to Xi'an?", 'Is the planetarium open on Monday?'):
            with self.subTest(current=current):
                stored = preview(first, city, 'en')
                published, events, lookups, result, _ = followup(first, stored, current, 'en')
                self.assertIsNone(result)
                self.assertEqual((published, lookups, answer(events)), ([], [], ''))

    def test_on_other_intents_are_untouched(self):
        os.environ[SWITCH] = '1'
        first, city, current, locale = CASES[0]
        for intent in ('plan', 'discuss'):
            with self.subTest(intent=intent):
                stored = preview(first, city, locale)
                _, events, _, result, _ = followup(first, stored, current, locale, intent=intent)
                self.assertIsNotNone(result)
                self.assertEqual(context(events)['status'], 'plan_preview')

    def test_outside_a_plan_the_switch_changes_nothing(self):
        os.environ[SWITCH] = 'yes'                            # never read: no planning, no new branch
        text = '故宫需要提前预约吗？'
        wire = flow(text, city=None, days=None, intent='consult', index=0, questions=(), reply='需要。')
        wire['field_sources'] = []
        _, events, _, result = run(wire, text)
        self.assertIsNone(result)
        self.assertEqual(context(events)['authority'], 'none')

    def test_only_zero_or_one(self):
        from cj_api.lio_planning_consult import planning_consult_enabled
        for value, expected in (('0', False), ('1', True)):
            with patch.dict(os.environ, {SWITCH: value}):
                self.assertIs(planning_consult_enabled(), expected)
        for value in ('on', 'true', ' 1', ''):
            with self.subTest(value=value), patch.dict(os.environ, {SWITCH: value}), self.assertRaises(ValueError):
                planning_consult_enabled()
        first, city, current, locale = CASES[0]
        stored = preview(first, city, locale)
        with patch.dict(os.environ, {SWITCH: 'on'}), self.assertRaises(ValueError):
            followup(first, stored, current, locale)

    def test_registered_for_hong_kong(self):
        import pathlib
        path = pathlib.Path(__file__).resolve().parents[3] / 'deploy' / 'hk' / 'configuration.py'
        if not path.exists():
            self.skipTest('deploy tree not present')
        self.assertIn("'" + SWITCH + "'", path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
