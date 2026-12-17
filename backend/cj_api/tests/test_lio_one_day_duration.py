"""#3325: a request for one full day, worded without a number, is a one-day plan and not a "for how many days?" question."""
import json
import unittest

from test_lio_consult_city import RESOLVED
from test_lio_missing_duration import missing, parse
from test_lio_planning_flow import answer, context, run


class OneDay(unittest.TestCase):
    def test_the_worker_shows_one_day_instead_of_asking_how_many(self):
        for text, city, quote, locale, place in (
                ('Plan a full day in Shanghai for me.', 'Shanghai', 'a full day', 'en', 'The Bund'),
                ('帮我安排北京一整天的行程', '北京', '一整天', 'zh', '故宫博物院')):
            for empty in (True, False):
                with self.subTest(text=text, empty=empty):
                    wire = missing(text, city)
                    if empty:
                        wire['field_sources'] = [dict(field='duration_days', source_index=0, quote='')]
                    days = [dict(day_index=1, activities=[dict(place_name=place, verb='visit', period='morning')])]
                    with self.assertLogs('cj_usage.audit') as audit:
                        saved, events, _, _ = run(wire, text, locale=locale, resolution=dict(RESOLVED, requested_name=city),
                                                  discussion_output=json.dumps(dict(answer='...', days=days)))
                    self.assertEqual(saved, [])
                    state = context(events)
                    self.assertEqual(state['status'], 'plan_preview')
                    self.assertEqual(state['facts']['duration_days'],
                                     dict(value=1, sources=[dict(message_id='national-message', quote=quote)]))
                    self.assertIn(place, answer(events))
                    self.assertNotIn(wire['reply'], answer(events))
                    self.assertIn('duration_value_restored=1', ' '.join(audit.output))

    def test_the_forms_that_state_one_day(self):
        for text, city, quote in (('Plan a full day in Shanghai for me.', 'Shanghai', 'a full day'),
                                  ('plan a whole day in Beijing', 'Beijing', 'a whole day'),
                                  ('Could you plan a day in Shanghai, please?', 'Shanghai', 'a day'),
                                  ('Please plan me one full day in Beijing!', 'Beijing', 'one full day'),
                                  ('Help me plan a day trip to Shanghai', 'Shanghai', 'a day'),
                                  ('规划一整天的上海', '上海', '一整天'),
                                  ('请帮我安排一下北京整整一天。', '北京', '整整一天')):
            with self.subTest(text=text):
                intake, _, facts = parse(missing(text, city), text)
                self.assertEqual(intake.duration_days, 1)
                self.assertEqual(facts['duration_days']['sources'], [dict(message_id='current', quote=quote)])

    def test_anything_more_or_less_than_that_request_keeps_the_question(self):
        for text in ('Plan half a day in Shanghai', 'Plan a relaxed afternoon in Shanghai', 'Plan a trip to Shanghai',
                     'Plan a full day in Shanghai and two more in Beijing', 'Plan a full day in Shanghai, maybe more',
                     'Plan a full day in Shanghai, actually no', 'Do not plan a full day in Shanghai',
                     'If it rains, plan a full day in Shanghai', 'Plan a day in Shanghai next month',
                     'Plan a day trip to Shanghai from Beijing', 'Plan a full day of meetings in Shanghai',
                     'Plan a full day in Shanghai for my parents', 'I spent a full day in Shanghai',
                     'Is a full day in Shanghai enough?', 'Plan each day in Shanghai', 'Plan another day in Shanghai',
                     '帮我安排上海半天', '别安排上海一整天', '帮我安排上海一整天开会', '帮我安排上海一整天，也可能两天',
                     '上海一整天够吗', '如果下雨，安排上海一整天', '帮我安排上海'):
            with self.subTest(text=text):
                city = next(name for name in ('Shanghai', '上海') if name in text)
                intake, _, facts = parse(missing(text, city), text)
                # Some of these come back as the plain "how many days?" question, which carries no length at all.
                self.assertIsNone(getattr(intake, 'duration_days', None))
                self.assertNotIn('duration_days', facts)

    def test_no_grant_and_no_city_the_host_does_not_know(self):
        text = 'Plan a full day in Shanghai for me.'
        wire = missing(text, 'Shanghai')
        for change in (dict(planning_request_index=None), dict(publication_hold=dict(source_index=0, quote=text)),
                       dict(intent='cancel')):
            with self.subTest(change=change):
                self.assertIsNone(parse(dict(wire, **change), text)[0].duration_days)
        unknown = 'Plan a full day in Nowhereville'
        self.assertIsNone(parse(missing(unknown, 'Nowhereville'), unknown)[0].duration_days)

    def test_only_the_latest_message_supplies_it(self):
        earlier = 'Plan a full day in Shanghai'
        wire = missing('Shanghai', 'Shanghai', index=1)
        wire['city']['source_index'] = 0
        self.assertIsNone(parse(wire, 'Shanghai', earlier)[0].duration_days)


if __name__ == '__main__':
    unittest.main()
