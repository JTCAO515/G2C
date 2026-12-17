"""#3325: the intake is told that a day without a digit is duration_days=1.

The six sentences below still got "For how many days?" after #3345, whose host rule only takes a whole-message match.
What the model returns cannot be asserted here; these pin the instruction, and that the host keeps a length of 1 quoted
from each of them.
"""
import json
import unittest
from datetime import date
from types import SimpleNamespace

from cj_api.local_lio_national import intake_prompt
from test_lio_missing_duration import missing, parse
from test_lio_planning_flow import answer, context, original, run


SENTENCES = (
    ('Plan a day in Shanghai for me and my wife.', 'Shanghai', 'a day'),
    ('Plan a full day in Shanghai for me, I love food.', 'Shanghai', 'a full day'),
    ('I want to spend a day in Shanghai. Can you plan it?', 'Shanghai', 'a day'),
    ('What should I do with a full day in Shanghai?', 'Shanghai', 'a full day'),
    ('帮我安排上海一整天，带两个孩子', '上海', '一整天'),
    ('我在上海有一天时间，帮我排一下', '上海', '一天'),
)


class OneDayPrompt(unittest.TestCase):
    def test_the_intake_is_told_how_to_read_one_day(self):
        for locale in ('en', 'zh'):
            system = intake_prompt(locale, [SimpleNamespace(question_day=date(2026, 12, 17))])
            self.assertIn('when the length of the requested plan is a day, a full day, one day, 一天 or 一整天, '
                          'return duration_days=1 and quote those exact words.', system)
            self.assertIn('state no length.', system)

    def test_a_quoted_length_of_one_is_kept(self):
        for text, city, quote in SENTENCES:
            with self.subTest(text=text):
                wire = missing(text, city)
                wire['duration_days'] = 1
                wire['field_sources'] = [ref for ref in wire['field_sources'] if ref['field'] != 'duration_days']
                wire['field_sources'].append(dict(field='duration_days', source_index=0, quote=quote))
                intake, _, facts = parse(wire, text)
                self.assertEqual(intake.duration_days, 1)
                self.assertEqual(facts['duration_days'], dict(value=1, sources=[dict(message_id='current', quote=quote)]))


class QuotedDay(unittest.TestCase):
    def ask(self, text, quote, *, root=0):
        locale = 'zh' if '上海' in text else 'en'
        wire = missing(text, '上海' if locale == 'zh' else 'Shanghai')
        wire.update(duration_days=1, planning_request_index=root, question_fields=[], reply='OK.',
                    field_sources=[dict(field='duration_days', source_index=0, quote=quote)])
        days = [dict(day_index=1, activities=[dict(place_name='外滩' if locale == 'zh' else 'The Bund',
                                                   verb='visit', period='morning')])]
        saved, events, lookups, _ = run(wire, text, locale=locale,
                                        discussion_output=json.dumps(dict(answer='...', days=days)))
        self.assertEqual(saved, [])
        return context(events), answer(events), lookups

    def test_daily_units_and_nested_excursions_do_not_supply_the_length(self):
        for text, quote in (
                ('Plan a trip to Shanghai on 500 yuan a day.', 'a day'),
                ('Plan my Shanghai trip with two meals a day.', 'a day'),
                ('Plan a trip to Shanghai including a day trip to Suzhou.', 'a day'),
                ('帮我规划上海行程，预算一天五百元。', '一天'),
                ('帮我规划上海行程，一天两顿饭。', '一天'),
                ('帮我规划上海行程，其中一天去苏州。', '一天'),
                ('帮我规划上海行程，包括苏州一日游。', '一日'),
                ('帮我规划上海行程，明天出发，预算一天五百元。', '一天'),
                ('帮我规划上海行程，星期日出发，一天吃两顿饭。', '一天'),
                ('帮我规划上海行程，一天吃两顿饭。', '一天'),
                ('帮我规划上海行程，有一天想去苏州，预算一天五百元。', '一天'),
                ('Plan a trip to Shanghai on USD 100 a day.', 'a day'),
                ('Plan a trip to Shanghai on a day in March, USD 100 a day.', 'a day'),
                ('Plan a trip to Shanghai including a full day trip to Suzhou.', 'a full day'),
                ('Plan a trip to Shanghai with a budget of 500 RMB/day.', 'day'),
                ('Plan a trip to Shanghai starting Sunday on 500 RMB/day.', 'day'),
                ('Plan a trip to Shanghai with a budget of 500 RMB/day.', 'RMB/day'),
                ('Plan a trip to Shanghai including a day trip to Suzhou and a day trip to Hangzhou.', 'a day'),
                ('Plan a trip to Shanghai on USD 100 a day with two meals a day.', 'a day'),
                ('帮我规划上海行程，预算五百元/天。', '元/天'),
                ('帮我规划上海行程，包括苏州一日游和杭州一日游。', '一日'),
                ('帮我规划上海行程，包括苏州一日游和杭州一日游。', '杭州一日游'),
                ('帮我规划上海行程，包括苏州一日游、杭州一日游及无锡一日游。', '一日游'),
                ('帮我规划上海行程，预算一天五百元，一天吃两顿饭。', '一天'),
                ('帮我规划上海行程，明天去天津，预算一天五百元。', '一天'),
                ('帮我规划上海行程，去日月光广场，预算一天五百元。', '一天'),
                ('帮我规划上海行程，哪一天去外滩好？预算一天五百元。', '一天'),
                ('帮我规划上海行程，哪一天去外滩好？', '哪一天'),
                ('Plan a trip to Shanghai. Which day is best for museums?', 'Which day'),
                ('帮我规划上海行程，一天吃两顿饭。哪一天去博物馆好？', '一天'),
                ('Plan a trip to Shanghai on USD 100 a day. Which day is best for museums?', 'a day'),
                ('Plan a trip to Shanghai with two meals a day. What day is best for museums?', 'day'),
                ('Plan a trip to Shanghai with a day trip to Suzhou.', 'a day'),
                ('Plan Shanghai with a one-day trip to Suzhou.', 'one-day'),
                ('Plan a trip to Shanghai with a day trip to Suzhou and a day trip to Hangzhou.', 'a day'),
                ('Plan a trip to Shanghai with two meals a day and a day trip to Suzhou.', 'a day')):
            for source in (quote, text):
                for root in (0, None):
                    with self.subTest(text=text, source=source, root=root):
                        state, reply, lookups = self.ask(text, source, root=root)
                        self.assertEqual((state['status'], lookups), ('needs_details', []))
                        self.assertNotIn('duration_days', state['facts'])
                        self.assertIn('几天' if '上海' in text else 'days', reply)
                        if root is None:
                            self.assertEqual(state['authority'], 'none')

    def test_explicit_length_survives_a_second_day_reference_in_either_projection(self):
        for text, quote in (
                ('Plan a trip to Shanghai for a day on USD 100 a day.', 'a day'),
                ('Plan a full day trip to Shanghai on USD 100 a day.', 'a full day'),
                ('帮我安排上海一日游，一天吃两顿饭。', '一日'),
                ('帮我规划上海一天，明天出发，预算一天五百元。', '一天'),
                ('Plan a one-day trip to Shanghai on USD 100 a day.', 'one-day'),
                ('Plan a one-day itinerary for Shanghai with two meals a day.', 'one-day'),
                ('帮我规划上海行程，只玩一天就好，预算一天五百元。', '一天'),
                ('帮我规划上海行程，预算一天五百元，只玩一天就好。', '一天'),
                ('帮我规划上海一日游，预算五百元/天。', '一日'),
                ('Plan a trip to Shanghai on 500 RMB/day. A day is all I have.', 'A day'),
                ('Plan a day in Shanghai on USD 100 a day with two meals a day.', 'a day'),
                ('Plan a one-day trip to Shanghai including a day trip to Suzhou.', 'day'),
                ('Help me plan a day trip to Shanghai.', 'a day'),
                ('Plan a day in Shanghai with two meals a day. Which day is best?', 'a day'),
                ('Plan a one-day itinerary for Shanghai. Which day is best?', 'day'),
                ('帮我规划上海一天，哪一天去外滩好？', '一天'),
                ('帮我规划上海行程，只玩一天就好，哪一天去外滩好？预算一天五百元。', '一天')):
            for source in (quote, text):
                for root in (0, None):
                    with self.subTest(text=text, source=source, root=root):
                        state, reply, _ = self.ask(text, source, root=root)
                        self.assertEqual(state['status'], 'plan_preview')
                        self.assertEqual(state['facts']['duration_days'],
                                         dict(value=1, sources=[dict(message_id='national-message', quote=source)]))
                        self.assertIn('外滩' if '上海' in text else 'The Bund', reply)
                        if root is None:
                            self.assertEqual(state['authority'], 'none')

    def test_with_can_introduce_the_requested_day_trip_without_creating_a_new_root(self):
        for text, quote in (
                ('Help me with a day trip to Shanghai.', 'a day'),
                ('Can you help me with a day trip to Shanghai?', 'a day'),
                ('Help me with a one-day trip to Shanghai.', 'one-day'),
                ('Please help me with a full day trip to Shanghai.', 'a full day'),
                ('For this trip can you help me with a day trip to Shanghai?', 'a day'),
                ('Help me with a day trip to Shanghai on USD 100 a day.', 'a day'),
                ('Help me with a day trip to Shanghai with two meals a day. Which day is best?', 'a day')):
            for source in (quote, text):
                with self.subTest(text=text, source=source):
                    planned, reply, lookups = self.ask(text, source)
                    self.assertEqual((planned['status'], planned['authority'], len(lookups)), ('plan_preview', 'plan', 1))
                    self.assertEqual(planned['authority_source_message_ids'], ['national-message'])
                    self.assertEqual(planned['facts']['duration_days'],
                                     dict(value=1, sources=[dict(message_id='national-message', quote=source)]))
                    self.assertIn('The Bund', reply)
                    consult, _, lookups = self.ask(text, source, root=None)
                    self.assertEqual((consult['status'], consult['authority'], lookups), ('consult', 'none', []))
                    self.assertNotIn('authority_source_message_ids', consult)

    def test_a_separate_trip_before_with_keeps_the_outing_out_of_the_total(self):
        for text in ('Help me with a trip to Shanghai with a day trip to Suzhou.',
                     'Help me with my Shanghai itinerary with a day trip to Suzhou.'):
            for source in ('a day', text):
                for root in (0, None):
                    with self.subTest(text=text, source=source, root=root):
                        state, _, lookups = self.ask(text, source, root=root)
                        self.assertEqual((state['status'], state['authority'], lookups), ('consult', 'none', []))
                        self.assertNotIn('duration_days', state['facts'])

    def test_a_duration_does_not_promote_a_consultation_to_a_planning_request(self):
        text = 'A day is all I have. Plan Shanghai on 500 RMB/day.'
        for source in ('A day', text):
            planned, _, _ = self.ask(text, source)
            self.assertEqual(planned['status'], 'plan_preview')
            self.assertEqual(planned['facts']['duration_days']['value'], 1)
            consult, _, lookups = self.ask(text, source, root=None)
            self.assertEqual((consult['authority'], consult['status'], lookups), ('none', 'consult', []))

    def test_a_specific_rate_quote_cannot_borrow_a_length_from_outside_it(self):
        for text, rate in (
                ('Plan a one-day itinerary for Shanghai with two meals a day.', 'two meals a day'),
                ('帮我规划上海行程，只玩一天就好，预算一天五百元。', '一天五百元')):
            for root in (0, None):
                with self.subTest(rate=rate, root=root):
                    state, _, lookups = self.ask(text, rate, root=root)
                    self.assertEqual((state['status'], lookups), ('needs_details', []))
                    self.assertNotIn('duration_days', state['facts'])

    def dated(self, text, source, root):
        zh = '上海' in text
        wire = missing(text, '上海' if zh else 'Shanghai')
        wire.update(duration_days=1, planning_request_index=root, question_fields=[], reply='OK.',
                    start_date='2026-11-12', field_sources=[
                        dict(field='duration_days', source_index=0, quote=source),
                        dict(field='start_date', source_index=0, quote='明天' if zh else 'tomorrow')])
        saved, events, lookups, _ = run(wire, text, locale='zh' if zh else 'en')
        return context(events), lookups, [v for k, v in events if k == 'registered'], saved

    def test_arrival_does_not_turn_a_side_trip_or_rate_into_a_publishable_day(self):
        for text, quote in (
                ('Plan a trip to Shanghai, starting with a day trip to Suzhou. We arrive tomorrow.', 'a day'),
                ('Help me with a Shanghai trip for two people with a day trip to Suzhou. I arrive tomorrow.', 'a day'),
                ('Plan a trip to Shanghai on USD 100 a day from tomorrow. What is the best day to visit the Bund?', 'a day'),
                ('Plan a trip to Shanghai on USD 100 a day from tomorrow. What is the best day to visit the Bund?', 'best day'),
                ('Plan a trip to Shanghai with a day trip to Suzhou on the second day. We arrive tomorrow.', 'a day'),
                ('Plan a trip to Shanghai with a day trip to Suzhou on the second day. We arrive tomorrow.', 'second day'),
                ('Plan a trip to Shanghai, with my parents, including a full day trip to Suzhou. We arrive tomorrow.', 'a full day'),
                ('Plan a Shanghai trip. Start with a day trip to Suzhou. I arrive tomorrow.', 'a day'),
                ('Plan a Shanghai trip with a guided day trip to Suzhou. We arrive tomorrow.', 'day trip'),
                ('帮我规划上海行程，包括苏州一日游和杭州一日游。明天抵达。', '一日'),
                ('帮我规划上海行程，明天抵达，一天吃两顿饭，第二天去外滩。', '一天')):
            for source in (quote, text):
                for root in (0, None):
                    with self.subTest(text=text, source=source, root=root):
                        state, lookups, registered, saved = self.dated(text, source, root)
                        self.assertEqual((lookups, registered, saved), ([], [], []))
                        self.assertNotIn('duration_days', state['facts'])
                        self.assertIn(state['status'], ('needs_details', 'consult'))
                        if state['status'] == 'needs_details':
                            self.assertEqual(state['facts']['start_date']['value'], '2026-11-12')
                        if root is None:
                            self.assertEqual(state['authority'], 'none')

    def test_an_explicit_hold_wins_even_when_a_real_day_and_arrival_are_known(self):
        for text, quote in (
                ('Plan a trip to Shanghai, starting with a day trip to Suzhou. We arrive tomorrow.', 'a day'),
                ('Plan a full day in Shanghai. We arrive tomorrow.', 'a full day'),
                ('帮我规划上海一天。明天抵达。', '一天')):
            holds = (('先不保存。', '只想听建议，不保存。') if '上海' in text else
                     (' Do not save it.', ' Just give me ideas, no saving.', ' Don’t save it.'))
            for suffix in holds:
                for source in (quote, text + suffix):
                    for root in (0, None):
                        with self.subTest(text=text, suffix=suffix, source=source, root=root):
                            state, lookups, registered, saved = self.dated(text + suffix, source, root)
                            self.assertEqual((lookups, registered, saved), ([], [], []))
                            self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
                            self.assertEqual(state['authority_barrier_message_id'], 'national-message')

    def test_tomorrow_and_an_independent_day_keep_their_sources_without_promoting_a_read_only_turn(self):
        for text, quote in (
                ('Plan and save a one-day trip to Shanghai. I arrive tomorrow.', 'one-day'),
                ('Plan and save a full day in Shanghai on USD 100 a day. We arrive tomorrow.', 'a full day'),
                ('帮我规划并保存上海一日游。明天抵达，一天吃两顿。', '一日')):
            for source in (quote, text):
                with self.subTest(text=text, source=source):
                    state, lookups, registered, saved = self.dated(text, source, 0)
                    self.assertEqual((len(lookups), len(registered), len(saved)), (1, 1, 1))
                    self.assertEqual(state['facts']['duration_days'],
                                     dict(value=1, sources=[dict(message_id='national-message', quote=source)]))
                    self.assertEqual(state['facts']['start_date']['value'], '2026-11-12')
                    readonly, _, registered, saved = self.dated(text, source, None)
                    self.assertEqual((readonly['authority'], registered, saved), ('none', [], []))

    def test_a_day_from_a_prior_budget_is_still_a_rate_on_continue(self):
        earlier = 'Plan a trip to Shanghai on 500 yuan a day.'
        current = 'Please continue.'
        wire = missing(earlier, 'Shanghai')
        wire.update(duration_days=1, current_source_index=1, question_fields=[], reply='OK.',
                    field_sources=[dict(field='duration_days', source_index=0, quote='a day')])
        saved, events, lookups, _ = run(wire, current, locale='en', turns=(original(earlier), original(current)))
        self.assertEqual((saved, lookups), ([], []))
        self.assertNotIn('duration_days', context(events)['facts'])
        self.assertIn('days', answer(events))

    def test_whole_day_and_standalone_day_trip_keep_the_original_source(self):
        for text, quote in (
                ('Plan a day in Shanghai on 500 yuan a day.', 'a day'),
                ('Plan a full day in Shanghai with two meals a day.', 'a full day'),
                ('Plan a day trip to Shanghai.', 'a day'),
                ('帮我规划上海一日游。', '一日'),
                ('帮我安排上海一天，一天两顿饭。', '一天'),
                ('帮我安排上海一整天，一天五百元。', '一整天')):
            with self.subTest(text=text):
                state, reply, lookups = self.ask(text, quote)
                self.assertIn('外滩' if '上海' in text else 'The Bund', reply)
                self.assertEqual((state['status'], len(lookups)), ('plan_preview', 1))
                self.assertEqual(state['facts']['duration_days'],
                                 dict(value=1, sources=[dict(message_id='national-message', quote=quote)]))


if __name__ == '__main__':
    unittest.main()
