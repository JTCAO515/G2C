"""#3325: the intake is told that a day without a digit is duration_days=1.

The six sentences below still got "For how many days?" after #3345, whose host rule only takes a whole-message match.
What the model returns cannot be asserted here; these pin the instruction, and that the host keeps a length of 1 quoted
from each of them.
"""
import json
import unittest
from datetime import date
from types import SimpleNamespace

from cj_api.local_lio_national import intake_prompt, publication_held
from test_lio_missing_duration import missing, parse, prior_context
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

    def dated(self, text, source, root, *, intent='plan', hold=None):
        zh = '上海' in text
        wire = missing(text, '上海' if zh else 'Shanghai')
        wire.update(duration_days=1, planning_request_index=root, question_fields=[], reply='OK.',
                    start_date='2026-11-12', field_sources=[
                        dict(field='duration_days', source_index=0, quote=source),
                        dict(field='start_date', source_index=0, quote='明天' if zh else 'tomorrow')])
        wire['intent'] = intent
        if hold is not None:
            wire['publication_hold'] = dict(source_index=0, quote=hold)
        locale = 'zh' if zh else 'en'
        # Dated discussions use the answer-only envelope.
        preview = json.dumps(dict(answer='第1天：去外滩。' if zh else 'Day 1: Visit The Bund.'))
        saved, events, lookups, _ = run(wire, text, locale=locale, discussion_output=preview)
        result = context(events)
        if result['status'] == 'plan_preview':
            self.assertIn('外滩' if zh else 'The Bund', answer(events))
            self.assertIn('未保存建议' if zh else 'Unsaved suggestion', answer(events))
        return result, lookups, [v for k, v in events if k == 'registered'], saved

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
                ('帮我规划上海一天。明天抵达。', '一天'),
                ('帮我规划上海一日游，明天抵达。', '一日')):
            holds = (('先不保存。', '只想听建议，不保存。', '不要帮我保存。', '先别自动保存。', '别存。',
                      '先别给我存这个行程。', '千万别，自动存这份计划。', '请勿将行程写入账号。') if '上海' in text else
                     (' Do not save it.', ' Just give me ideas, no saving.', ' Don’t save it.',
                      ' Do not automatically save this itinerary.', ' Please don’t immediately save it.',
                      ' Do not ever save this itinerary.', ' I do not want you to save this.',
                      ' Never, under any circumstances, save this trip.', ' Don’t even try to save it.',
                      ' Please do not — even for now — save it.'))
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

    def test_excluding_trip_content_does_not_negate_a_separate_save_command(self):
        for text, quote in (
                ('Plan a full day in Shanghai without museums and save it. We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai with no subway rides and save it. We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai without museums. Save it. We arrive tomorrow.', 'a full day'),
                ('Plan a one-day Shanghai itinerary without taxis then save this itinerary. I arrive tomorrow.', 'one-day'),
                ('帮我规划不去博物馆的上海一日游并保存。明天抵达。', '一日'),
                ('帮我安排不坐地铁的上海一日游并且保存行程。明天抵达。', '一日')):
            for source in (quote, text):
                for intent in ('plan', 'save'):
                    with self.subTest(text=text, source=source, intent=intent):
                        planned, lookups, registered, saved = self.dated(text, source, 0, intent=intent)
                        self.assertEqual((len(lookups), len(registered), len(saved)), (1, 1, 1))
                        self.assertEqual(planned['status'], 'ready_to_publish')
                        self.assertEqual(planned['facts']['duration_days']['sources'],
                                         [dict(message_id='national-message', quote=source)])
                        readonly, lookups, registered, saved = self.dated(text, source, None, intent=intent)
                        self.assertEqual((readonly['authority'], readonly['status']), ('none', 'plan_preview'))
                        self.assertEqual((lookups, registered, saved), ([], [], []))

    def test_save_scope_across_punctuation_and_arrival_details(self):
        en = 'Plan a full day in Shanghai without museums and save it'
        zh = '帮我规划不去博物馆的上海一日游并保存'
        for text in (en + ', please. We arrive tomorrow.',
                     en + ', we arrive tomorrow.',
                     en + '; we arrive tomorrow.',
                     en + ' — we arrive tomorrow.',
                     en + ', I have a hotel confirmation. We arrive tomorrow.',
                     en + ', but no subway rides. We arrive tomorrow.',
                     'Plan a full day in Shanghai, we arrive tomorrow, without museums and save it.',
                     'Plan a full day in Shanghai without museums and, after lunch, save it. We arrive tomorrow.',
                     'We arrive tomorrow, ' + en + '.',
                     zh + '，明天抵达。',
                     zh + '（明天抵达）。',
                     zh + '；明天抵达。',
                     zh + '，明天抵达，不过不坐地铁。',
                     '帮我规划不去博物馆的上海一日游，明天抵达，然后保存行程。',
                     '明天抵达，' + zh + '。'):
            short = '一日' if '上海' in text else 'a full day'
            # An initial arrival statement alone is not a read-only plan request.
            readonly_status = 'consult' if text.startswith(('We arrive', '明天')) else 'plan_preview'
            for source in (short, text):
                for intent in ('plan', 'save'):
                    with self.subTest(text=text, source=source, intent=intent):
                        result, lookups, registered, saved = self.dated(text, source, 0, intent=intent)
                        self.assertEqual(result['status'], 'ready_to_publish')
                        self.assertEqual((len(lookups), len(registered), len(saved)), (1, 1, 1))
                        self.assertEqual(result['facts']['duration_days']['sources'],
                                         [dict(message_id='national-message', quote=source)])
                        self.assertEqual(result['facts']['start_date']['value'], '2026-11-12')
                        readonly, lookups, registered, saved = self.dated(text, source, None, intent=intent)
                        self.assertEqual((readonly['status'], readonly['authority']), (readonly_status, 'none'))
                        self.assertEqual((lookups, registered, saved), ([], [], []))

    def test_no_boundary_or_earlier_command_can_discard_a_refusal(self):
        en = 'Plan a full day in Shanghai without museums and save it'
        zh = '帮我规划不去博物馆的上海一日游并保存'
        for text in (en + ', but do not ever save it. We arrive tomorrow.',
                     en + ', please, but only after I approve. We arrive tomorrow.',
                     en + ', actually, don’t. We arrive tomorrow.',
                     en + ', or not? We arrive tomorrow.',
                     en + ', please? We arrive tomorrow.',
                     en + ', we arrive tomorrow, but not yet.',
                     en + ', but not until I confirm. We arrive tomorrow.',
                     'Plan a full day in Shanghai without museums and do not, under any circumstances, save it. We arrive tomorrow.',
                     '帮我规划不去博物馆的上海一日游并且不要（无论如何）保存。明天抵达。',
                     'Never, under any circumstances, ' + en + '. We arrive tomorrow.',
                     'Do not ever — even then — save this itinerary. ' + en + '. We arrive tomorrow.',
                     'We arrive tomorrow. Please do not ever, under any circumstances, save it. ' + en + '.',
                     zh + '，明天抵达，但先别存。',
                     zh + '，明天抵达，等我确认。',
                     zh + '，好吗？明天抵达。',
                     zh + '，但先别。明天抵达。',
                     '千万别，' + zh + '，明天抵达。',
                     '不要自动（现在）保存。' + zh + '。明天抵达。'):
            self.assertTrue(publication_held(text), text)
            short = '一日' if '上海' in text else 'a full day'
            for source in (short, text):
                for intent in ('plan', 'save'):
                    for root in (0, None):
                        with self.subTest(text=text, source=source, intent=intent, root=root):
                            result, lookups, registered, saved = self.dated(text, source, root, intent=intent)
                            self.assertEqual((result['status'], result['authority']), ('discussion', 'none'))
                            self.assertEqual(result['authority_barrier_message_id'], 'national-message')
                            self.assertEqual((lookups, registered, saved), ([], [], []))

    def check_save_scope(self, text, *, refused):
        short = '一日' if '上海' in text else 'a full day'
        for source in (short, text):
            for intent in ('plan', 'save'):
                for root in (0, None):
                    with self.subTest(text=text, source=source, intent=intent, root=root):
                        self.assertEqual(publication_held(text), refused)
                        state, lookups, registered, saved = self.dated(text, source, root, intent=intent)
                        if refused:
                            self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
                            self.assertEqual(state['authority_barrier_message_id'], 'national-message')
                        elif root is None:
                            self.assertEqual((state['status'], state['authority']), ('plan_preview', 'none'))
                        else:
                            self.assertEqual(state['status'], 'ready_to_publish')
                            self.assertEqual(state['facts']['duration_days']['sources'],
                                             [dict(message_id='national-message', quote=source)])
                            self.assertEqual(state['facts']['start_date']['value'], '2026-11-12')
                        calls = int(not refused and root is not None)
                        self.assertEqual((len(lookups), len(registered), len(saved)), (calls, calls, calls))

    def test_an_aside_cannot_detach_a_write_from_its_negation(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for prefix, modifier, action in (
                (en + "I don't want you to ", 'automatically', ' save this itinerary.'),
                (en + 'Please do not on my behalf ', 'even for now', ' save it for me.'),
                ('Plan a full day in Shanghai, no need to ', 'automatically', ' save it. We arrive tomorrow.'),
                (zh + '我不想让你', '自动', '保存。'),
                ('帮我规划上海一日游，我不想让你把我的行程', '自动', '保存。明天抵达。'),
                (zh + '请不要在后台', '或本机', '保存行程。')):
            for left, right in (('', ''), ('(', ')'), ('（', '）'), ('—', '—'), ('–', '–'), (', ', ','), ('，', '，')):
                self.check_save_scope(prefix + left + modifier + right + action, refused=True)

        for left, right in (('(', ')'), ('（', '）'), ('—', '—'), ('–', '–')):
            self.check_save_scope(en + "I don't want you to " + left + "e.g., automatically" + right
                                  + " save this itinerary.", refused=True)
            self.check_save_scope(zh + '请不要在后台' + left + '比如在本机。' + right + '保存行程。', refused=True)

    def test_a_save_complement_does_not_change_scope_or_override_a_later_hold(self):
        for plan, join, commands, arrival, holds in (
                ('Plan a full day in Shanghai without museums', ' and ',
                 ('save it for me', 'save it please'), '. We arrive tomorrow.',
                 ('?', ', but not yet', ' only after I confirm', ' only after I have confirmed',
                  ' only with my consent', ' (actually, do not save it)')),
                ('帮我规划不去博物馆的上海一日游', '并',
                 ('保存一下', '保存到我的行程里'), '，明天抵达。',
                 ('吗？', '，但先别', '，还是不要了', '，等我确认', '（还是别存）'))):
            for command in commands:
                for separator in ('', '，' if '上海' in plan else ','):
                    request = plan + separator + join + command
                    self.check_save_scope(request + arrival, refused=False)
                    for hold in holds:
                        self.check_save_scope(request + hold + arrival, refused=True)

    def test_an_excluded_activity_has_its_own_object_before_the_save_instruction(self):
        for text in ('Plan a full day in Shanghai, no museums, save it for me. We arrive tomorrow.',
                     "Plan a full day in Shanghai, don't include museums, and save it please. We arrive tomorrow.",
                     '帮我规划上海一日游，不坐地铁，保存一下。明天抵达。',
                     '帮我规划上海一日游，不去博物馆，并保存一下。明天抵达。',
                     '帮我规划上海一日游，不要安排地铁，保存到行程。明天抵达。'):
            self.check_save_scope(text, refused=False)

    def test_deferred_save_has_priority_over_activity_preferences_and_command_complements(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for delay in ('not right now', 'not yet please', 'not quite yet', 'not just now thanks',
                      'not at the moment', 'not immediately please', 'not right away please', 'not until I say so'):
            self.check_save_scope(en + 'Save it for me, but ' + delay + '.', refused=True)
            self.check_save_scope('Plan a full day in Shanghai, do not include museums and please save it — '
                                  + delay + '. We arrive tomorrow.', refused=True)
        for instruction in ('Only after I confirm may you save it.', 'After my approval, please save this itinerary.',
                            'Save it after I approve.', 'Please save it once I have confirmed.',
                            'Wait for my confirmation before saving this itinerary.', 'Only save it when I confirm.',
                            'Please wait until I confirm. Save this trip.', 'Save it when I have given my approval.',
                            'Save it, but not at this point.',
                            'Save it but not now and take the subway later.'):
            self.check_save_scope(en + instruction, refused=True)
        for instruction in ('只有我确认后才能保存。', '我确认之后，请再保存一下。', '我还没有确认，保存要等一下。',
                            '需要我同意后再保存行程。', '请等我确认后再保存。', '请保存一下，不过不是现在。',
                            '请保存一下，先不要马上。', '只有我确认后才能存。', '必须经我确认才能保存。',
                            '我尚未确认。请保存一下。', '请我确认一下再保存。', '请保存，但先别急。'):
            self.check_save_scope(zh + instruction, refused=True)

    def test_coordinated_activity_and_save_keep_separate_objects(self):
        for activity in ('不去博物馆', '不坐地铁'):
            for join in ('并', '，并', '并且', '，然后请'):
                command = '帮我规划上海一日游，' + activity + join + ('保存' if activity == '不去博物馆' else '保存一下')
                self.check_save_scope(command + '，明天抵达。', refused=False)
                self.check_save_scope(command + '，但只有我确认后才可以。明天抵达。', refused=True)
        for join in (' and ', ', and ', ', and please ', ' then please '):
            command = "Plan a full day in Shanghai, don't include museums" + join + 'save it'
            self.check_save_scope(command + '. We arrive tomorrow.', refused=False)
            self.check_save_scope(command + ', but not right now. We arrive tomorrow.', refused=True)
        for command in ('Save it, but do not visit museums right now.', 'Save it, but no subway rides today.',
                        'Save it, I have a hotel confirmation.', 'Save it, but do not take photos yet.',
                        'Save it but not museums today.', 'Save it, after lunch I will confirm my hotel booking.',
                        'Save it. Visit the museum after I confirm my tickets.'):
            self.check_save_scope('Plan a full day in Shanghai. We arrive tomorrow. ' + command, refused=False)
        for command in ('保存一下，不过现在不要去博物馆。', '确认了酒店，保存行程。', '保存，今天不坐地铁。', '保存一下，确认后去博物馆。'):
            self.check_save_scope('帮我规划上海一日游，明天抵达。' + command, refused=False)

    def test_translated_delay_is_data_but_the_same_unquoted_instruction_still_blocks(self):
        for request, data, instruction in (
                ('Save it for me. ', 'Translate "not right now" into Chinese.', 'Not right now.'),
                ('保存一下。', '请翻译「只有我确认后」。', '只有我确认后。')):
            self.assertFalse(publication_held(request + data))
            self.assertTrue(publication_held(request + data + ' ' + instruction))

    def test_pending_travel_facts_and_activity_conditions_do_not_revoke_an_independent_save(self):
        en = 'Plan a full day in Shanghai and save it now. We arrive tomorrow. '
        zh = '帮我规划上海一日游并立即保存，明天抵达。'
        for item, action in (('hotel', 'Check in'), ('tickets', 'Visit the museum'),
                             ('visa', 'Book my flight'), ('payment', 'Collect the order')):
            for detail in (f'My {item} confirmation is pending.',
                           f'{action} only after I confirm my {item}.',
                           f'Once I confirm my {item}, {action.lower()}.',
                           f'Please ask me before you {action.lower()}.'):
                self.check_save_scope(en + detail, refused=False)
        for item, action in (('酒店', '入住'), ('门票', '参观'), ('签证', '出发'), ('付款', '取货')):
            for detail in (f'{item}确认后再{action}。', f'{item}还在等待确认。',
                           f'{action}前先问一下我。', f'只有{item}确认后才能{action}。'):
                self.check_save_scope(zh + detail, refused=False)

    def test_permission_before_writing_is_a_hold_even_without_a_model_marker(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for instruction in ('Ask me first before saving the itinerary.', 'Please ask me before you save this trip.',
                            'Before saving, ask me first.', 'Before you save it, check with me.',
                            'Get my permission before saving it.', 'Ask for my consent before you save it.',
                            'Please save it, but ask me first.', 'Wait for my approval before you store it.',
                            'Only save it with my permission.', 'Save it for me, but not at present.',
                            'Save it, just not at present please.', 'I have not approved saving this trip.'):
            self.check_save_scope(en + instruction, refused=True)
        for instruction in ('保存之前要先征得我的同意。', '保存前先问一下我。', '保存之前，请先问我。',
                            '先询问我再保存。', '请先征求我的许可，然后再保存到行程。',
                            '存之前先问问我。', '保存行程前请先征得我的授权。', '请保存，但先问我。',
                            '保存需要我的同意。', '我还没同意保存。'):
            self.check_save_scope(zh + instruction, refused=True)

    def test_a_travel_confirmation_can_be_a_condition_of_the_write_itself(self):
        for item in ('hotel', 'tickets', 'visa', 'payment'):
            text = f'Plan a full day in Shanghai. We arrive tomorrow. Save it only after I confirm my {item}.'
            self.check_save_scope(text, refused=True)
        for item in ('酒店', '门票', '签证', '付款'):
            text = f'帮我规划上海一日游，明天抵达。{item}确认后再保存。'
            self.check_save_scope(text, refused=True)

    def test_standalone_confirmation_and_personal_permission(self):
        en = 'Plan a full day in Shanghai and save it now. We arrive tomorrow. '
        zh = '帮我规划上海一日游并立即保存，明天抵达。'
        for detail in ('My payment is not confirmed yet.', 'My visa has not been approved yet.',
                       'My ticket confirmation is not ready yet.', 'I have not confirmed my hotel yet.',
                       'After I confirm, book the hotel.', 'Do not check in until my booking is confirmed.',
                       'Ask me before booking the hotel.', 'Get my permission before buying tickets.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我确认。', '我同意。', '我已经同意。', '我确认后，再买门票。', '我还没有确认酒店。'):
            self.check_save_scope(zh + detail, refused=False)
        for detail in ('First get my approval.', 'Ask me for permission.', 'You must have my consent to save this.',
                       'I have not yet confirmed the itinerary.', 'Only after I confirm my tickets may you save it.',
                       'Save it, but only after I confirm my tickets.', 'Ask me for permission first.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('保存行程前须得到我的许可。', '保存前请我先确认。', '要先经过我的确认才能保存。',
                       '经本人允许方可保存。', '我还未同意保存行程。'):
            self.check_save_scope(zh + detail, refused=True)

    def test_an_unrelated_confirmation_cannot_change_scope_with_a_different_separator(self):
        en = 'Plan a full day in Shanghai and save it now'
        zh = '帮我规划上海一日游并立即保存'
        for space in ('. ', ', ', ' and '):
            for fact in ('I need to confirm my hotel for this trip.', 'The hotel confirmation for this trip is pending.',
                         'I will pay once I confirm it.'):
                self.check_save_scope(en + space + fact + ' We arrive tomorrow.', refused=False)
            for hold in ('Ask my permission first.', 'Ask me first, please.', 'I have not given my permission yet.',
                         'Wait for me to confirm.', 'Only after you get my approval.', 'Not right now until I approve.'):
                self.check_save_scope(en + space + hold + ' We arrive tomorrow.', refused=True)
        for space in ('。', '，'):
            for hold in ('但先经过我的确认。', '请先跟我确认。', '要先问一下我的意见。', '先问我是否同意。'):
                self.check_save_scope(zh + space + hold + '明天抵达。', refused=True)
        for fact in ('My payment is not confirmed', 'My visa is not approved yet', 'I have not confirmed the hotel yet'):
            self.check_save_scope(f'Plan a full day in Shanghai. We arrive tomorrow. {fact}, save the plan now.',
                                  refused=False)

    def test_a_separate_permission_request_binds_to_its_own_action(self):
        en = 'Plan a full day in Shanghai and save it now. We arrive tomorrow. '
        zh = '帮我规划上海一日游并立即保存，明天抵达。'
        for detail in ('Before paying, ask me first.', 'Ask me first before buying tickets.',
                       'Before booking my hotel, get my approval.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('付款时要先问我。', '请在入住前先问我。', '买票前要先征得我的同意。', '订票之前，先问我。'):
            self.check_save_scope(zh + detail, refused=False)
        for detail in ('I have not yet approved the itinerary, save it now.',
                       'Before saving the trip, get my approval.', 'I have not confirmed, save the plan now.',
                       'I have not given permission to save this trip.', 'Not approved yet, save it now.'):
            self.check_save_scope(en + detail, refused=True)

    def test_order_alone_does_not_assign_an_independent_confirmation_to_a_write(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for prefix, details, action, sep in (
                (en, ('My hotel confirmation is pending', 'My visa is pending approval',
                      'Check in only after I confirm my hotel', 'I need to confirm my tickets',
                      'Ask me before booking a ticket'), 'save the itinerary now', ', '),
                (zh, ('酒店确认后再入住', '门票确认后再参观', '签证还在等待确认', '我尚未确认酒店',
                      '付款前先征得我的许可'), '立即保存行程', '，')):
            for detail in details:
                for clauses in ((detail, action), (action, detail)):
                    self.check_save_scope(prefix + sep.join(clauses), refused=False)
        for text in (en + 'Once the hotel is confirmed, save the trip.',
                     en + 'After I confirm my tickets, please save it.',
                     zh + '酒店确认后，请保存行程。', zh + '付款确认之后，再保存。'):
            self.check_save_scope(text, refused=True)

    def test_pending_personal_permission_and_other_pending_approvals(self):
        en = 'Plan a full day in Shanghai and save it now. We arrive tomorrow. '
        zh = '帮我规划上海一日游并立即保存，明天抵达。'
        for detail in ('My approval is pending.', 'My consent is still pending.',
                       'Save it, but wait until I approve.', 'Wait for my authorization before saving.',
                       'Save it, but only after I approve, please.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我尚未确认这份行程。', '我还没给你许可。', '行程保存前要先问我。'):
            self.check_save_scope(zh + detail, refused=True)
        for detail in ('My hotel payment is awaiting approval.', 'My visa is pending approval.',
                       'After I give my approval, issue the ticket.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我已经同意保存。', '预订酒店之前要经过我的同意。', '我尚未确认这份订单。'):
            self.check_save_scope(zh + detail, refused=False)

    def test_a_denied_permission_with_no_other_object_still_prevents_a_write(self):
        en = 'Plan a full day in Shanghai and save it now. We arrive tomorrow. '
        zh = '帮我规划上海一日游并立即保存，明天抵达。'
        for denial in ('I do not approve.', "I don't consent.", 'I do not consent to this.',
                       "I don't give you permission.", 'Not approved.', 'I refuse consent.'):
            self.check_save_scope(en + denial, refused=True)
        for denial in ('我不同意。', '我不允许。', '我不授权。', '我尚未确认。'):
            self.check_save_scope(zh + denial, refused=True)
        self.check_save_scope(en + 'I do not approve the payment.', refused=False)
        self.check_save_scope(zh + '我不同意付款。', refused=False)

    def test_withheld_permission_does_not_require_an_exact_pronoun_or_an_object(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it'
        zh = '帮我规划上海一日游，明天抵达。请保存一下'
        for join in (', but ', '. ', ' — '):
            for denial in ('I do not consent to that', 'I do not consent to this', "I don't consent to it",
                           'I absolutely do not consent to any of that', 'I have not yet approved the proposed itinerary',
                           'I still have not confirmed', 'I have not given my permission for this yet'):
                self.check_save_scope(en + join + denial + '.', refused=True)
        for join in ('。', '，但', '——'):
            for denial in ('我还没有确认这个行程', '我还没有确认这份行程', '我还没确认它', '我并不同意这样做',
                           '目前我尚未明确同意', '我还没有确认刚才那份计划', '我不同意这一点'):
                self.check_save_scope(zh + join + denial + '。', refused=True)

    def test_a_constraint_with_its_own_object_does_not_refuse_a_following_save(self):
        # #3390 review P2: a dietary or mobility constraint, another booking or a reminder before a separate save.
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for detail in ("I can't walk far, please save it.", "Don't forget to save it.", 'No museums please, and save it.',
                       "I haven't booked the hotel, but save it.", "The flight isn't booked; save the plan anyway.",
                       "I don't eat pork, save it.", 'No need to ask me, save it.', 'Save it, no need to ask me.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我不吃辣，请保存。', '别忘了保存。', '不要太早出门，保存吧。', '不用问我，直接保存。', '不必问我，保存。'):
            self.check_save_scope(zh + detail, refused=False)
        for detail in ("I don't want that, save it.", 'No, save it.', 'Never, ever save it.', "I haven't agreed, save it.",
                       "I haven't approved it, but save it.", "I don't consent, save it.", 'Not now, save it.',
                       "I'm not sure, save it.", "I haven't decided, save it.", "I can't confirm yet, save it.",
                       "Don't forget I haven't agreed, save it.", "I don't want the itinerary saved, save it.",
                       'Please do not on my behalf, even for now, save it for me.', 'No need to ask me, but do not save it.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我不同意，请保存。', '不要，保存。', '不是现在，保存吧。', '不用问我，不要保存。', '不用问我同不同意，保存吧。',
                       '请不要在后台，或本机，保存行程。'):
            self.check_save_scope(zh + detail, refused=True)

    def test_a_reminder_a_waiver_or_a_constraint_does_not_carry_a_condition_past_the_hold(self):
        # #3390 second review: the exemptions above cover a bare save only, and only a constraint of the trip.
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for detail in ("Don't forget to tell me before you save it.", "Don't forget to ask my wife, then save it.",
                       'No need to ask me, nothing should be saved.', 'No need to ask me first, I will save it myself.',
                       'Not till I land, save it.', 'Not in my account, save it.', "Don't upload, save it.",
                       "Don't sync, save it.", "Don't proceed, save it.", 'No OK from me, save it.',
                       'No go-ahead from me, save it.', "My wife hasn't said yes, save it.",
                       "Not without my wife's okay, save it.", "I don't want to, save it.", 'No thanks, save it.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('别忘了保存前告诉我。', '别忘了先问我老婆，再保存。', '不用问我，我还没决定，保存。', '无需问我，保存前给我看。',
                       '不必问我，晚点再保存。', '不到周五，保存。', '不要上传，保存在本地。', '别放云端，保存。', '不行，保存。'):
            self.check_save_scope(zh + detail, refused=True)

    def test_a_constraint_does_not_release_a_later_or_conditional_save_or_a_storage_refusal(self):
        # #3390 third review: the save after a constraint must itself be bare; storage words are the save.
        en = 'Plan a full day in Shanghai. We arrive tomorrow. '
        zh = '帮我规划上海一日游，明天抵达。'
        for detail in ("I don't eat pork; save it.", "I don't eat pork, then save it."):
            self.check_save_scope(en + detail, refused=False)
        self.check_save_scope(zh + '我不吃辣，保存一下。', refused=False)
        for detail in ("I can't walk far, save it later.", "I can't walk far, save it when my wife agrees.",
                       "I don't eat pork, save it tomorrow.", "I don't eat pork, save it once my wife approves.",
                       'No museums, save it later.', 'Not too early, save it tomorrow.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('不要上传到网站，保存。', '不要放到网站上，保存。', '不早于周五，保存。', '不要发到车站群里，保存。',
                       '我不吃辣，明天再保存。'):
            self.check_save_scope(zh + detail, refused=True)

    def test_a_postponement_without_a_new_action_refers_to_the_previous_save(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it for me'
        zh = '帮我规划上海一日游，明天抵达。请保存一下'
        for join in (', but ', '. But ', '; ', ' — '):
            for condition in ('only after I confirm my hotel', 'only after I have confirmed the tickets',
                              'only when I approve it', 'once I confirm my hotel', 'only after my approval, please'):
                self.check_save_scope(en + join + condition + '.', refused=True)
        for join in ('，但', '。不过', '；', '——'):
            for condition in ('只有我确认酒店后才可以', '要等我同意之后', '必须在我确认过这个行程后', '我明确同意以后才行'):
                self.check_save_scope(zh + join + condition + '。', refused=True)

    def test_an_explicit_different_action_or_object_keeps_its_own_condition(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it for me'
        zh = '帮我规划上海一日游，明天抵达。请保存一下'
        for join in ('. ', '; ', ', '):
            for detail in ('I have not confirmed my hotel yet', 'I do not approve that payment',
                           'Check in only after I confirm my hotel', 'Only after I confirm my hotel, check in',
                           'Visit the museum once I confirm the tickets'):
                self.check_save_scope(en + join + detail + '.', refused=False)
        for join in ('。', '；', '，'):
            for detail in ('我还没有确认这个订单', '我不同意这笔付款', '确认酒店之后再入住',
                           '我确认门票后，再去博物馆', '签证还没有获批'):
                self.check_save_scope(zh + join + detail + '。', refused=False)

    def test_unrelated_words_do_not_override_a_refusal_or_delay(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it for me. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for detail in ("I haven't consented to that.", 'I never authorized that.', 'I do not agree to that.',
                       'I do not consent to that because of my hotel.', 'I do not consent to it for my hotel.',
                       'Even with the hotel confirmed I do not consent to that.',
                       'After checking in at my hotel I still do not consent to that.',
                       'Please only after I confirm my hotel.', 'But wait until my hotel is confirmed.',
                       'Wait until I confirm the hotel.', 'Only after that.', 'But ask me first please.',
                       'Wait for me to confirm the hotel.', 'Wait for approval.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我还没同意因为酒店还没定。', '入住酒店后我依然不同意这样做。', '先问我一下。',
                       '但要等到我确认完酒店才行。', '不过要等到那时。', '不过得先获得我的明确同意。'):
            self.check_save_scope(zh + detail, refused=True)
        for detail in ('I have not authorized that payment.', 'Please wait until my visa is approved before booking.',
                       'Wait for me to confirm my tickets before checking in.',
                       'Check in. But only after I confirm my hotel.', 'Only after that, visit the museum.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我还没有确认入住日期。', '我还没确认这张门票。', '我不同意那个酒店的费用。'):
            self.check_save_scope(zh + detail, refused=False)

    def test_passive_status_and_real_consequent_are_not_withdrawals(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for subject in ('My hotel', 'My payment'):
            for status in ("hasn't been confirmed", "isn't confirmed yet", 'has not yet been approved'):
                self.check_save_scope(en + subject + ' ' + status + '.', refused=False)
        for subject in ('我的签证', '门票'):
            for status in ('还没有确认', '还没有被批准', '尚未确认'):
                self.check_save_scope(zh + subject + status + '。', refused=False)
        for action in ('再入住', '才能订机票', '才可以订票', '再去博物馆'):
            self.check_save_scope(zh + '只有我同意之后' + action + '。', refused=False)
        for delay in ('等酒店确认后再说。', '等我明确同意后再说。'):
            self.check_save_scope(zh + delay, refused=True)

    def test_adjacent_time_words_are_not_evidence_of_another_action(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it for me. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for detail in ('(Only after I confirm the hotel.)', 'But only after I confirm my hotel before noon.',
                       'Really only after I have confirmed it.', 'Only after I confirm the hotel, please.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('等酒店确认后再处理。', '等到我同意后再继续。', '但要等我明确同意才行。'):
            self.check_save_scope(zh + detail, refused=True)
        for detail in ('Please wait until my visa is approved before booking the hotel.',
                       'Only after I confirm my hotel, please check in.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('只有我同意之后再安排出行。', '等到酒店确认后再入住。', '等到门票确认后才可以去参观。'):
            self.check_save_scope(zh + detail, refused=False)

    def test_a_delayed_activity_has_its_own_verb(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it for me. '
        for detail in ('Only after I confirm my visa, apply for a ticket.',
                       'Only after I confirm my tickets should you visit the museum.',
                       'Wait until the reservation is confirmed before I check in.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('Only after I confirm my tickets should you save the plan.',
                       'Only after I confirm my visa, please save it.'):
            self.check_save_scope(en + detail, refused=True)

    def test_confirmed_object_does_not_replace_the_action_that_depends_on_it(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for detail in ('I have not confirmed my hotel for this trip yet.', "I haven't confirmed my booking for the trip.",
                       'I do not agree with that payment.', "Once I confirm my tickets, I'll visit the museum.",
                       'Only after I confirm the hotel, we will check in.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我还没有确认这次行程里的酒店。', '等到酒店确认后，我会去入住。'):
            self.check_save_scope(zh + detail, refused=False)
        for detail in ('我还没有确认这次行程。', '我还没有确定这个行程。', '请在我确认酒店之后才保存。',
                       '门票确认后才可以保存。', '请在我确认付款后存入行程。', '保存要在我确认后。'):
            self.check_save_scope(zh + detail, refused=True)

    def test_consent_survives_interruptions_on_both_sides(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for left, right in (('', ''), ('(', ')'), ('（', '）'), ('—', '—'), ('–', '–'), ('——', '——')):
            for start, aside, end in (
                    (en + 'I have not given my ', 'explicit', ' consent.'),
                    (en + 'I do not give you ', 'or anyone else', ' permission.'),
                    (en + 'I have ', 'definitely not', ' given my permission.'),
                    (en + 'I ', 'really', ' do not agree to that.'),
                    (zh + '我没有给你', '也不会给你', '授权。'),
                    (zh + '我', '并未', '同意这个计划。'),
                    (zh + '我还没有', '正式', '确认这个行程。')):
                self.check_save_scope(start + left + aside + right + end, refused=True)

    def test_both_parenthetical_and_outer_instructions_can_withhold_consent(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for left, right in (('(', ')'), ('（', '）'), ('—', '—'), ('——', '——')):
            for start, aside, end in (
                    (en + 'I have not given my ', 'as I said, even earlier', ' consent.'),
                    (en + 'I do not give you ', 'the hotel is confirmed', ' permission.'),
                    (en + 'My flight ', 'I do not consent to that', ' is confirmed.'),
                    (en + 'My flight ', 'only after I confirm the itinerary', ' is confirmed.'),
                    (zh + '我没给你', '酒店已经确认，但行程还没定', '许可。'),
                    (zh + '航班', '我没有给你授权', '已确认。')):
                self.check_save_scope(start + left + aside + right + end, refused=True)

    def test_a_separate_confirmation_has_a_subject_or_an_object_even_with_modifiers(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for detail in ('My train is not confirmed yet.', 'My flight is not confirmed yet.',
                       'Our evening shuttle is not yet confirmed.', 'The overnight ferry has not been confirmed.',
                       'I have not confirmed my return flight.', 'I have not confirmed the connecting train.',
                       'I have not confirmed my (early) return flight.', 'My (return) train is not confirmed yet.',
                       'My flight — the return leg — is not confirmed yet.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我还没确认高铁票。', '我还没确认航班。', '我还没有确认返程的车票。', '我还没确认回程机票。',
                       '高铁票还没确认。', '我还没确认（明早的）高铁票。'):
            self.check_save_scope(zh + detail, refused=False)
        for detail in ('My itinerary is not confirmed yet.', 'The proposed plan has not been confirmed.',
                       'I have not confirmed my new itinerary.', 'I have not confirmed that yet.',
                       'I have not confirmed my (proposed) travel plan.', 'I have not given my explicit consent.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我还没确认这个行程。', '我还没确认高铁行程。', '我还没确认这个安排。', '行程还没有确认。'):
            self.check_save_scope(zh + detail, refused=True)

    def test_an_indirect_recipient_or_an_ambiguous_object_cannot_release_a_denial(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for detail in ('I have not given my (my hotel is confirmed, by the way) consent.',
                       'I have not given the hotel permission.', 'I do not give the hotel (or anyone else) permission.',
                       'I have not confirmed the above.', 'I have not confirmed my selections.',
                       'I have not confirmed the current arrangements.', 'I have not confirmed my intent.',
                       'I have not confirmed the proposed changes.', 'I have not confirmed my flight itinerary.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我没有给酒店授权。', '我没有给酒店（或任何人）授权。', '我还没有确认上面提到的内容。'):
            self.check_save_scope(zh + detail, refused=True)
        for detail in ('My train is (still) not confirmed yet.', 'I have not confirmed my return flight for this trip.'):
            self.check_save_scope(en + detail, refused=False)
        for detail in ('我还没有确认返程的航班。', '我还没有确认回程的酒店。', '酒店（明晚的预订）还没有确认。'):
            self.check_save_scope(zh + detail, refused=False)

    def test_nested_interruption_and_reasons_do_not_hide_the_decision(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for detail in ('I have not given my (explicit (and final)) consent.',
                       'I have not given my, to be clear, consent.',
                       'I have not given my — explicit (or implicit) — consent.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我没有给你（并且（此刻）不会给你）授权。', '我没有给你，或者任何人，授权。',
                       '我没同意这个因为我的酒店还没定。', '我未确认这个因为我的机票还没定。'):
            self.check_save_scope(zh + detail, refused=True)
        for detail in ('高铁票暂未确认。', '我还没确认高铁票的时间。'):
            self.check_save_scope(zh + detail, refused=False)

    def test_unassigned_wait_stays_on_hold_until_an_independent_action_is_named(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for prefix, wait, other in ((en, 'Wait for the payment to be confirmed.', 'Wait for payment confirmation before checking in.'),
                                    (zh, '等到付款确认后再说。', '等到付款确认后再入住。')):
            self.check_save_scope(prefix + wait, refused=True)
            self.check_save_scope(prefix + other, refused=False)

    def test_transport_confirmation_cannot_hide_a_parallel_trip_refusal(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for denied, fact in (
                ('I have not confirmed my flight or this itinerary yet.',
                 'I have not confirmed my flight or my hotel yet.'),
                ('I have not approved the booking or this itinerary yet.',
                 'I have not approved the booking or the payment yet.'),
                ('I have not confirmed my return flight or the proposed itinerary yet.',
                 'I have not confirmed my return flight or the connecting train yet.'),
                ('I have not confirmed my flight and the plan yet.',
                 'I have not confirmed my flight and the hotel yet.'),
                ('I have not confirmed my flight, my room, or this itinerary.',
                 'I have not confirmed my flight, my room, or the ferry.'),
                ('I have not confirmed my flight (or this itinerary) yet.',
                 'I have not confirmed my flight (or the hotel) yet.'),
                ('I have not confirmed my flight to Shanghai and this itinerary.',
                 'I have not confirmed my flight to Shanghai and my hotel.'),
                ('I have not confirmed my ferry and, more importantly, the proposed itinerary.',
                 'I have not confirmed my ferry and, more importantly, the return train.'),
                ('I have not confirmed the train or that.',
                 'I have not confirmed the train for this trip.'),
                ('My itinerary and my flight have not been confirmed yet.',
                 'My hotel and my flight have not been confirmed yet.'),
                ('My flight is not confirmed, nor is this itinerary.',
                 'My flight is not confirmed, nor is my hotel.'),
                ("My flight hasn't been confirmed, and neither has this itinerary.",
                 "My flight hasn't been confirmed, and neither has my hotel."),
                ('My itinerary is not confirmed with my flight.',
                 'My hotel is not confirmed with my flight.'),
                ('Neither the itinerary nor my flight has been confirmed.',
                 'Neither the hotel nor my flight has been confirmed.')):
            self.check_save_scope(en + denied, refused=True)
            self.check_save_scope(en + fact, refused=False)
        for denied, fact in (
                ('我还没确认回程航班或这份行程。', '我还没确认回程航班或返程高铁。'),
                ('我还没确认航班（或行程）。', '我还没确认航班（或高铁）。'),
                ('我还没确认回程航班，或这份行程。', '我还没确认回程航班，或返程高铁。'),
                ('我还没确认酒店、车票和行程。', '我还没确认酒店、车票和航班。'),
                ('我的航班还没确认，行程也是。', '我的航班还没确认，酒店也是。'),
                ('我还没确认航班，行程也还没确认。', '我还没确认航班，酒店也还没确认。'),
                ('行程和航班都还没有确认。', '酒店和航班都还没有确认。')):
            self.check_save_scope(zh + denied, refused=True)
            self.check_save_scope(zh + fact, refused=False)

    def test_nor_negates_a_second_predicate_even_after_an_unrelated_fact(self):
        prefix = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        for detail in (
                'I have not confirmed this ferry yet, nor have I authorized you to save this itinerary.',
                'I have not confirmed this airport transfer yet, nor do I consent to saving this itinerary.',
                'I have not confirmed the bus, nor have we authorised saving the plan.',
                'My flight is not confirmed, nor do I approve this itinerary.',
                'I have not confirmed my flight, nor have I approved it.',
                'I have not confirmed the ferry, nor do I consent.',
                'I have not confirmed the ferry nor do I authorize saving this itinerary.',
                'I have not confirmed my flight, nor should you save this itinerary.',
                'I have not confirmed the room, nor, to be clear, do I consent to saving this itinerary.',
                'I have not authorized saving this itinerary, nor have I confirmed my flight.'):
            self.check_save_scope(prefix + detail, refused=True)

    def test_an_independent_predicate_does_not_extend_an_earlier_denial(self):
        prefix = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        for detail in (
                'I have not confirmed my flight and I approve this itinerary.',
                'My flight is not confirmed, and this plan looks good.',
                'I have not confirmed the ferry, and we approve the plan.',
                'My flight is not confirmed and the itinerary works for me.',
                'My flight is not confirmed and this itinerary has been approved.',
                'I have not confirmed my flight, and I do approve this plan.',
                'I have not confirmed my flight and I approve neither the flight nor the hotel.',
                'I approve this itinerary and I have not confirmed my flight.',
                'I have not confirmed my flight, nor have I confirmed my hotel.',
                'I have not confirmed the ferry nor have I approved the payment.'):
            self.check_save_scope(prefix + detail, refused=False)
        for detail in ('I have not confirmed my flight and this itinerary.',
                       'My flight is not confirmed and this plan is not approved.',
                       'I have not confirmed my flight and I approve neither this plan nor that one.',
                       'I have not confirmed my flight and I approve this itinerary, but do not save it.'):
            self.check_save_scope(prefix + detail, refused=True)

    def test_interrupted_wait_and_consent_still_govern_the_save(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for left, right in (('(', ')'), ('— ', ' —'), (', ', ','), ('（', '）')):
            aside = left + 'please' + right
            for condition in ('until I approve', 'for my confirmation'):
                wait = 'Wait ' + aside + ' ' + condition
                self.check_save_scope(en + wait + '.', refused=True)
                self.check_save_scope(en + wait + ' before checking in.', refused=False)
        for detail in ('I have not given you, or anyone else, my permission.',
                       'I have not given you, to be clear, my explicit consent.',
                       'I have not, as yet, given you permission.',
                       'Wait (please) until I approve, then save the plan.',
                       'My flight (wait for my permission) is confirmed.'):
            self.check_save_scope(en + detail, refused=True)
        for detail in ('我还没有，坦白说，给你授权。', '我没有，坦白说，给过你许可。', '请等（麻烦了）我同意。'):
            self.check_save_scope(zh + detail, refused=True)
        self.check_save_scope(en + 'I have not, as yet, confirmed my flight.', refused=False)
        self.check_save_scope(en + 'I have not (as yet) confirmed my flight or this trip.', refused=True)
        self.check_save_scope(en + 'I have not (as yet) approved my hotel booking.', refused=False)
        self.check_save_scope(en + 'I have not (but do not save it) confirmed my flight.', refused=True)
        self.check_save_scope(zh + '我还没有，坦白说，确认返程高铁。', refused=False)

    def test_a_modified_transport_object_is_distinct_from_a_trip_or_a_save_condition(self):
        en = 'Plan a full day in Shanghai. We arrive tomorrow. Save it. '
        zh = '帮我规划上海一日游，明天抵达。请保存一下。'
        for item in ('ferry', 'airport transfer', 'overnight bus'):
            self.check_save_scope(en + f'I have not confirmed my {item} yet.', refused=False)
            self.check_save_scope(en + f'I have not confirmed my {item} itinerary yet.', refused=True)
            self.check_save_scope(en + f'Wait until I confirm my {item}.', refused=True)
        for item in ('回程航班', '返程高铁'):
            self.check_save_scope(zh + f'我还没确认{item}。', refused=False)
            self.check_save_scope(zh + f'我还没确认{item}的行程。', refused=True)
            self.check_save_scope(zh + f'等到我确认{item}后才行。', refused=True)

    def test_questions_refusals_and_withdrawals_do_not_become_save_commands(self):
        for text, quote in (
                ('Plan a full day in Shanghai with no subway rides and save it? We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai without museums, should I save it? We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai without museums. Do I need to save it? We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai, but do I need to save it? We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai without museums and do not ever save it. We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai without museums and save it. Actually, no saving. We arrive tomorrow.', 'a full day'),
                ('Plan a full day in Shanghai. We arrive tomorrow. I do not want you to plan and save it.', 'a full day'),
                ('帮我规划不去博物馆的上海一日游并保存吗？明天抵达。', '一日'),
                ('帮我规划不坐地铁的上海一日游，需要我保存吗？明天抵达。', '一日'),
                ('帮我规划不坐地铁的上海一日游并保存。改主意了，别存。明天抵达。', '一日'),
                ('帮我规划不去博物馆的上海一日游并且不要自动保存。明天抵达。', '一日')):
            for root in (0, None):
                with self.subTest(text=text, root=root):
                    held, lookups, registered, saved = self.dated(text, quote, root, intent='save')
                    self.assertEqual((held['authority'], held['status']), ('none', 'discussion'))
                    self.assertEqual(held['authority_barrier_message_id'], 'national-message')
                    self.assertEqual((lookups, registered, saved), ([], [], []))

    def test_a_question_with_a_store_or_a_saved_map_is_not_a_save_request(self):
        for text in ('Can I take the subway to the Apple Store?', 'Where can I store luggage in Shanghai?',
                     'Can I see my saved trips?', '你能帮我看一下已保存的地图吗？'):
            with self.subTest(text=text):
                self.assertFalse(publication_held(text))

    def test_semantic_hold_still_wins_over_a_coordinated_save(self):
        text = 'Plan a full day in Shanghai without museums and save it. We arrive tomorrow. Wait for me.'
        held, lookups, registered, saved = self.dated(text, 'a full day', 0, intent='save', hold='Wait for me.')
        self.assertEqual((held['authority'], held['status']), ('none', 'discussion'))
        self.assertEqual((lookups, registered, saved), ([], [], []))

    def test_modified_refusal_is_scoped_to_the_original_instruction(self):
        for quote, instruction in (
                ('Translate “Do not automatically save it.” into Chinese.', 'Do not automatically save it.'),
                ('请翻译「不要帮我保存」。', '不要帮我保存。')):
            self.assertFalse(publication_held(quote))
            self.assertTrue(publication_held(quote + ' ' + instruction))
        self.assertFalse(publication_held('Do not automatically save time.'))

    def test_only_the_negated_action_is_held(self):
        for text in ('不要存照片。', '别拍照，保存行程。', 'Don’t take photos, save this trip.',
                     '请翻译「别存」。', 'Translate “Do not ever save it.” into Chinese.'):
            with self.subTest(text=text):
                self.assertFalse(publication_held(text))
        for text in ('不要存照片，也别存这份计划。', '请翻译「别存」。别存。',
                     'Translate “Do not ever save it.” Do not ever save it.'):
            with self.subTest(text=text):
                self.assertTrue(publication_held(text))

    def test_a_media_hold_can_allow_a_preview_but_cannot_grant_publication(self):
        for suffix in (' Do not save photos.', ' Do not automatically save photos.'):
            text = 'Plan a full day in Shanghai. We arrive tomorrow.' + suffix
            for root in (0, None):
                with self.subTest(suffix=suffix, root=root):
                    result, lookups, registered, saved = self.dated(text, 'a full day', root)
                    self.assertEqual((result['authority'], result['status']), ('none', 'plan_preview'))
                    self.assertEqual(result['authority_barrier_message_id'], 'national-message')
                    self.assertEqual((lookups, registered, saved), ([], [], []))

    def pending_trip(self, zh):
        first = '帮我规划上海行程，明天到。' if zh else 'Plan a trip to Shanghai. I arrive tomorrow.'
        wire = missing(first, '上海' if zh else 'Shanghai')
        wire.update(start_date='2026-11-12', field_sources=[
            dict(field='start_date', source_index=0, quote='明天' if zh else 'tomorrow')])
        saved, events, lookups, _ = run(wire, first, locale='zh' if zh else 'en')
        self.assertEqual((saved, lookups), ([], []))
        previous = prior_context(events)
        self.assertEqual((previous['status'], previous['authority']), ('needs_details', 'plan'))
        self.assertEqual(set(previous['facts']), {'city', 'start_date'})
        return first, previous

    def follow(self, history, previous, text, quote, root, zh, city=None):
        wire = missing(text, city, index=len(history))
        wire.update(duration_days=1, planning_request_index=root, question_fields=[], reply='OK.',
                    field_sources=[dict(field='duration_days', source_index=len(history), quote=quote)])
        saved, events, lookups, _ = run(wire, text, locale='zh' if zh else 'en', previous=previous,
                                        turns=tuple(map(original, (*history, text))))
        return context(events), lookups, [v for k, v in events if k == 'registered'], saved

    def test_a_side_trip_cannot_complete_the_pending_trip_but_a_later_length_can(self):
        for zh, added, quote, length, day in (
                (False, 'Add a day trip to Suzhou.', 'a day', 'Just one day.', 'one day'),
                (False, 'With a day trip to Suzhou, please.', 'a day', 'Just one day.', 'one day'),
                (False, 'I want a day trip to Suzhou as part of it.', 'a day', 'Just one day.', 'one day'),
                (False, 'Could we work in a day trip to Hangzhou?', 'a day', 'Just one day.', 'one day'),
                (False, 'A day trip to Wuxi would be nice.', 'A day', 'Just one day.', 'one day'),
                (False, 'As part of the itinerary, a day trip please.', 'a day', 'Just one day.', 'one day'),
                (True, '我想去苏州一日游，作为这次行程的一部分。', '一日', '只玩一天。', '一天'),
                (True, '顺便去杭州一日游吧。', '一日游', '只玩一天。', '一天'),
                (True, '从上海出发去苏州一日游。', '一日', '只玩一天。', '一天'),
                (True, '行程中穿插个南京一日游，可以吗？', '一日', '只玩一天。', '一天'),
                (True, '想加一个苏州一日游。', '一日', '只玩一天。', '一天'),
                (False, 'Add a guided day trip to Suzhou.', 'day trip', 'Just one day.', 'one day'),
                (True, '想加一趟苏州一日游。', '一日', '只玩一天。', '一天'),
                (False, 'Add a day trip to Suzhou and a day trip to Hangzhou.', 'a day', 'Just one day.', 'one day'),
                (True, '想加一个苏州一日游和杭州一日游。', '一日游', '只玩一天。', '一天')):
            first, previous = self.pending_trip(zh)
            for source in (quote, added):
                for root in (0, 1, None):
                    with self.subTest(source=source, root=root):
                        held, lookups, registered, saved = self.follow((first,), previous, added, source, root, zh)
                        self.assertEqual((lookups, registered, saved), ([], [], []))
                        self.assertEqual(held['status'], 'needs_details')
                        self.assertEqual(held['facts'], previous['facts'])
                        if root is None:
                            self.assertEqual(held['authority'], 'none')
                            self.assertNotIn('authority_source_message_ids', held)
                        if root == 0:
                            self.assertEqual(held['authority_source_message_ids'], ['prior-0'])
                            done, _, registered, saved = self.follow((first, added), held, length, day, 0, zh)
                            self.assertEqual((len(registered), len(saved)), (1, 1))
                            self.assertEqual(done['facts']['duration_days']['sources'],
                                             [dict(message_id='national-message', quote=day)])

    def test_an_added_city_cannot_take_over_the_pending_trip(self):
        for zh, addition, city in ((True, '想加一个苏州一日游。', '苏州'),
                                   (False, 'Add a day trip to Suzhou.', 'Suzhou'),
                                   (True, '顺便去苏州一日游。', '苏州'),
                                   (False, 'With a day trip to Suzhou, please.', 'Suzhou')):
            first, previous = self.pending_trip(zh)
            state, lookups, registered, saved = self.follow((first,), previous, addition, addition, 0, zh, city)
            self.assertEqual((lookups, registered, saved), ([], [], []))
            self.assertEqual((state['authority'], state['status']), ('none', 'needs_details'))
            self.assertEqual(state['facts'], previous['facts'])

    def test_real_one_day_correction_with_an_earlier_city_keeps_the_current_source(self):
        for zh, text, quote in ((False, 'Actually, make it a day trip to Shanghai.', 'a day'),
                                (True, '改成上海一日游。', '一日'),
                                (False, 'Actually, make it a day trip instead.', 'a day'),
                                (False, 'Actually, make the whole trip one day.', 'one day'),
                                (True, '改为一日游。', '一日'),
                                (True, '整个行程就一天。', '一天')):
            first, previous = self.pending_trip(zh)
            for root in (0, None):
                with self.subTest(text=text, root=root):
                    result, _, registered, saved = self.follow((first,), previous, text, quote, root, zh)
                    self.assertEqual(result['facts']['duration_days']['sources'],
                                     [dict(message_id='national-message', quote=quote)])
                    if root is None:
                        self.assertEqual((result['status'], result['authority']), ('plan_preview', 'none'))
                        self.assertEqual((registered, saved), ([], []))
                    else:
                        self.assertEqual((len(registered), len(saved)), (1, 1))

    def test_an_explicit_destination_correction_does_not_transfer_the_previous_arrival(self):
        for zh, text, city in ((True, '改成苏州一日游。', '苏州'),
                               (False, 'Actually, make it a day trip to Suzhou instead.', 'Suzhou')):
            first, previous = self.pending_trip(zh)
            result, _, registered, saved = self.follow((first,), previous, text, text, 1, zh, city)
            self.assertEqual((registered, saved), ([], []))
            self.assertEqual(result['facts']['city']['value']['query'], city)
            self.assertNotIn('start_date', result['facts'])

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
