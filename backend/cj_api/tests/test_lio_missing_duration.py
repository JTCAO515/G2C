"""#3088: repair an explicit missing length without creating a planning grant."""
import json
import unittest
from types import SimpleNamespace

from cj_agent.lio_intake_optional_schema import OptionalIntake
from cj_api.lio_city import resolve
from cj_api.lio_flow_intake import parse_flow
from cj_api.local_lio_national import NationalLioPlanning
from cj_needs.domain import InvalidInput
from test_lio_city import data as city_catalog
from test_lio_consult_city import RESOLVED
from test_lio_memory_guard import memory_texts
from test_lio_plan_memory import MemoryRun
from test_lio_planning_flow import answer, context, flow, original, run


def missing(text, city='北京', index=0):
    wire = flow(text, city=city, days=None, intent='plan', index=index,
                questions=('duration_days',), reply='你打算玩几天？' if city == '北京' else 'How many days?')
    wire.update(version='LIO-planning-intake.8', planning_request_index=index, needs_tools=False)
    return wire


def parse(wire, text, *earlier, offset=0):
    turns = tuple(map(original, (*earlier, text)))
    refs = tuple(dict(message_id=f'prior-{i}') for i in range(len(earlier)))
    return parse_flow(json.dumps(wire), turns, refs, 'current', None, schema=OptionalIntake, memory_offset=offset)


def prior_context(events):
    """The worker fixture calls the latest message national-message, then prior-0 on the next turn."""
    previous = context(events)
    for fact in previous['facts'].values():
        for source in fact['sources']:
            source['message_id'] = 'prior-0'
    if 'authority_barrier_message_id' in previous:
        previous['authority_barrier_message_id'] = 'prior-0'
    if 'authority_source_message_ids' in previous:
        previous['authority_source_message_ids'] = ['prior-0']
    return previous


class MissingDuration(unittest.TestCase):
    def test_worker_requests_and_displays_all_days_without_saving(self):
        for text, city, quote, places in (
                ('帮我规划北京两天', '北京', '两天', ('故宫博物院', '颐和园')),
                ('帮我规划北京2天', '北京', '2天', ('故宫博物院', '颐和园')),
                ('plan 3 days in Beijing', 'Beijing', '3 days', ('Forbidden City', 'Summer Palace', 'Temple of Heaven'))):
            for empty in (True, False):
                with self.subTest(text=text, empty=empty):
                    wire = missing(text, city)
                    if empty:
                        wire['field_sources'] = [dict(field='duration_days', source_index=0, quote='')]
                    days = [dict(day_index=i, activities=[dict(place_name=name, verb='visit', period='morning')])
                            for i, name in enumerate(places, 1)]
                    zh = city == '北京'
                    with self.assertLogs('cj_usage.audit') as audit:
                        saved, events, lookups, _ = run(wire, text, locale='zh' if zh else 'en',
                            resolution=dict(RESOLVED, requested_name=city),
                            discussion_output=json.dumps(dict(answer='...', days=days)))
                    self.assertEqual((saved, len(lookups)), ([], 1))
                    state = context(events)
                    self.assertEqual((state['authority'], state['status']), ('plan', 'plan_preview'))
                    self.assertEqual(state['facts']['duration_days'], dict(value=len(days),
                        sources=[dict(message_id='national-message', quote=quote)]))
                    prompts = [json.loads(v)[1] for k, v in events if k == 'discussion_input']
                    self.assertEqual(len(prompts), 1)
                    self.assertIn(f'complete {len(days)}-day itinerary', prompts[0])
                    self.assertIn('no start date', prompts[0])
                    reply = answer(events)
                    self.assertTrue(reply.startswith(city + (' · 未保存建议' if zh else ' · Unsaved suggestion')))
                    self.assertNotIn(wire['reply'], reply)
                    for i, name in enumerate(places, 1):
                        self.assertIn(f'第{i}天' if zh else f'Day {i}', reply)
                        self.assertIn(name, reply)
                    self.assertIn('duration_value_restored=1', ' '.join(audit.output))

    def test_explicit_trip_nouns_and_source_boundaries(self):
        for text, city, quote, days in (('规划北京1日游', '北京', '1日', 1), ('去成都玩三天', '成都', '三天', 3),
                                        ('帮我规划北京两天的行程。', '北京', '两天', 2),
                                        ('Plan a 3-day trip to Beijing.', 'Beijing', '3-day', 3)):
            with self.subTest(text=text):
                intake, _, facts = parse(missing(text, city), text)
                self.assertEqual(intake.duration_days, days)
                self.assertEqual(facts['duration_days']['sources'], [dict(message_id='current', quote=quote)])

    def test_only_a_single_complete_trip_request(self):
        for text in ('帮我规划北京两天，上海三天', '帮我规划北京两天，改为三天', '帮我规划北京两天或三天', '帮我规划北京两天，也就是两天', '帮我规划北京2至3天',
                     '帮我规划北京两天半', '帮我规划北京两天的行程，算了', '帮我规划北京两天。更正，时间未定',
                     '不是帮我规划北京两天', '别这样做：帮我规划北京两天', '如果有空，帮我规划北京两天',
                     '翻译：帮我规划北京两天', '帮我规划北京第2天', '帮我规划北京两天后出发',
                     '帮我规划北京3日的行程', '帮我规划北京三日', '帮我规划北京12月3日',
                     '帮我规划北京0天', '帮我规划北京367天', '帮我规划北京，安排两天会议',
                     'plan 3 days in Beijing, actually make it shorter', 'plan 3 days in Beijing or Shanghai',
                     'do not plan 3 days in Beijing', 'plan 3 days in Beijing next month, or maybe 4',
                     'plan a trip to Beijing in 3 days', 'plan day 3 in Beijing', 'plan 2 or 3 days in Beijing'):
            with self.subTest(text=text):
                wire = missing(text, '北京' if '北京' in text else 'Beijing')
                intake, _, facts = parse(wire, text)
                self.assertIsNone(intake.duration_days)
                self.assertNotIn('duration_days', facts)

    def test_model_city_cannot_absorb_a_date_correction_or_uncertainty(self):
        for text, city in (('plan 3 days in May', 'May'), ('帮我规划北京改成两天', '北京改成'),
                           ('帮我规划北京或上海两天', '北京或上海'), ('帮我规划北京大概两天', '北京大概'),
                           ('帮我规划两天', '帮我'), ('plan 3 days', 'plan')):
            with self.subTest(text=text):
                self.assertIsNone(parse(missing(text, city), text)[0].duration_days)

    def test_only_confirming_or_changing_city_does_not_adopt_a_rejected_duration(self):
        for text, query, locale in (
                ('帮我规划北京不打算玩三天', '北京不打算玩', 'zh'),
                ('帮我规划北京少于三天', '北京少于', 'zh'),
                ('帮我规划北京未必会待三天', '北京未必会待', 'zh'),
                ('帮我规划北京三天，还是算了', '北京', 'zh'),
                ('帮我规划北京两天或三天', '北京', 'zh'),
                ('Do not plan 3 days in Beijing', 'Beijing', 'en'),
                ('Plan 3 days in Beijing, actually no', 'Beijing', 'en'),
                ('Plan Beijing fewer than 3 days', 'Beijing fewer than', 'en'),
                ('Plan 2 days or 3 days in Beijing', 'Beijing', 'en')):
            zh = locale == 'zh'
            wire = missing(text, query)
            wire['city']['normalized_name'] = '北京市'
            wire['reply'] = '你打算玩几天？' if zh else 'How many days?'
            first = run(wire, text, locale=locale, resolution=resolve(city_catalog(), query, normalized_name='北京市'))
            previous = prior_context(first[1])
            withdrawn = text in ('帮我规划北京三天，还是算了', 'Do not plan 3 days in Beijing')
            for city in (('北京', '上海') if zh else ('Beijing', 'Shanghai')):
                follow = missing(city, city, index=1)
                follow.update(planning_request_index=0, reply=wire['reply'])
                second = run(follow, city, locale=locale, previous=previous, turns=(original(text), original(city)),
                             resolution=resolve(city_catalog(), city),
                             discussion_output=json.dumps(dict(answer='第1天，第2天，第3天' if zh else 'Day 1, Day 2, Day 3')))
                for turn, (saved, events, lookups, _) in enumerate((first, second), 1):
                    with self.subTest(text=text, city=city, turn=turn):
                        state = context(events)
                        self.assertNotIn('duration_days', state['facts'])
                        if withdrawn:
                            self.assertEqual(state['authority'], 'none')
                            self.assertEqual(state['status'], 'discussion' if turn == 1 else 'consult')
                        else:
                            self.assertEqual(state['status'], 'needs_details')
                        self.assertEqual((saved, lookups), ([], []))
                        self.assertFalse(any(k == 'discussion_input' for k, _ in events))
                        self.assertEqual(answer(events), wire['reply'])

    def test_latest_explicit_request_can_supply_its_own_days_after_a_denial(self):
        first = '帮我规划北京不打算玩三天'
        wire = missing(first, '北京不打算玩')
        wire['city']['normalized_name'] = '北京市'
        saved, events, _, _ = run(wire, first, resolution=resolve(city_catalog(), wire['city']['query'], normalized_name='北京市'))
        self.assertEqual(saved, [])
        previous = prior_context(events)
        text = '帮我规划北京两天'
        saved, events, _, _ = run(missing(text, index=1), text, previous=previous,
                                  turns=(original(first), original(text)), resolution=RESOLVED,
                                  discussion_output=json.dumps(dict(answer='第1天逛故宫，第2天游颐和园。')))
        self.assertEqual(saved, [])
        self.assertEqual(context(events)['status'], 'plan_preview')
        self.assertEqual(context(events)['facts']['duration_days'],
                         dict(value=2, sources=[dict(message_id='national-message', quote='两天')]))
        self.assertIn('第2天', answer(events))
        self.assertNotIn('第3天', answer(events))

    def test_a_valid_model_duration_outside_the_literal_city_list_still_uses_its_original_source(self):
        text = '帮我规划广州三天'
        for quote in ('', '三天'):
            with self.subTest(quote=quote):
                wire = missing(text, '广州')
                wire.update(duration_days=3, field_sources=[dict(field='duration_days', source_index=0, quote=quote)])
                self.assertEqual(parse(wire, text)[2]['duration_days'],
                                 dict(value=3, sources=[dict(message_id='current', quote='三天')]))

    def test_city_quote_or_normalized_name_cannot_define_the_duration_boundary(self):
        for text, query in (('帮我规划北京不打算玩三天', '北京'), ('帮我规划北京不打算玩三天', '北京不打算玩'),
                            ('帮我规划北京少于三天', '北京'), ('Plan Beijing for at most 3 days', 'Beijing'),
                            ('Plan Beijing for at most 3 days', 'Beijing for at most'),
                            ('plan 3 days in Beijing-unless', 'Beijing-unless')):
            with self.subTest(text=text, query=query):
                wire = missing(text, query)
                wire['city'].update(quote=text, normalized_name='北京市')
                self.assertIsNone(parse(wire, text)[0].duration_days)

    def test_source_is_current_even_with_earlier_turns_and_memory_slots(self):
        text = '帮我规划北京两天'
        shifted = missing(text, index=1)
        self.assertEqual(parse(shifted, text, offset=1)[2]['duration_days']['sources'],
                         [dict(message_id='current', quote='两天')])
        earlier = '帮我规划北京两天'
        for text in ('两天', '帮我规划两天', '帮我规划上海两天'):
            with self.subTest(text=text):
                wire = missing(text, index=1)
                wire['city']['source_index'] = 0
                self.assertIsNone(parse(wire, text, earlier)[0].duration_days)
        for text in ('帮我规划北京', '帮我规划北京366天'):
            with self.subTest(text=text):
                wire = missing(text, index=1)
                intake, _, facts = parse(wire, text, earlier, offset=1)
                if text.endswith('366天'):
                    self.assertEqual(facts['duration_days'], dict(value=366, sources=[dict(message_id='current', quote='366天')]))
                else:
                    self.assertIsNone(intake.duration_days)
                    self.assertNotIn('duration_days', facts)

    def test_days_only_in_an_unindexed_memory_message_do_not_fill_the_plan(self):
        text = '帮我规划北京行程'
        remembered = '帮我规划北京两天'
        wire = missing(text)
        calls, events = [], []

        def stream(binding, key, registration, argument, **kwargs):
            calls.append(registration)
            self.assertEqual(memory_texts(argument[0]), [remembered])
            yield json.dumps(wire)

        def event(binding, state, kind, value='', **kwargs):
            events.append((kind, value))
            return SimpleNamespace(sequence=state.sequence + 1)

        worker = SimpleNamespace(memory_run=MemoryRun([remembered]), lio_memory=None, provider=object(),
                                 message_context=None, _registered_stream=stream, _event=event)
        planner = NationalLioPlanning(None, SimpleNamespace(scene_context=lambda *a: None))
        planner.context = lambda *a: ((original(text),), (), None)
        planner.execute(worker, SimpleNamespace(message_id='current', run_id='run', scope='scope'),
                        SimpleNamespace(sequence=0), text, SimpleNamespace(question_day=original(text).question_day, locale='zh'))
        self.assertEqual(calls, ['model.lio_intake.9'])
        self.assertNotIn('duration_days', context(events)['facts'])
        self.assertEqual(answer(events), wire['reply'])

    def test_no_new_grant_no_overwrite_and_no_repair_of_invalid_input(self):
        text = '帮我规划北京两天'
        wire = missing(text)
        for change in (dict(planning_request_index=None), dict(publication_hold=dict(source_index=0, quote=text)),
                       dict(intent='cancel')):
            with self.subTest(change=change):
                self.assertIsNone(parse(dict(wire, **change), text)[0].duration_days)
        empty = [dict(field='duration_days', source_index=0, quote='')]
        with self.assertLogs('cj_usage.audit') as audit:
            fixed = parse(dict(wire, duration_days=2, field_sources=empty), text)
        self.assertEqual(fixed[2]['duration_days']['sources'][0]['quote'], '两天')
        self.assertIn('duration_restored=1 duration_value_restored=0', ' '.join(audit.output))
        wire_with_source = dict(wire, duration_days=2,
                                field_sources=[dict(field='duration_days', source_index=0, quote=text)])
        self.assertEqual(parse(wire_with_source, text)[2]['duration_days']['sources'][0]['quote'], text)
        with self.assertRaises(InvalidInput):
            parse(dict(wire, field_sources=[dict(field='duration_days', source_index=0, quote='三天')]), text)
        for days in (3, True, '2', 2.5):
            with self.subTest(days=days), self.assertRaises(InvalidInput):
                parse(dict(wire, duration_days=days, field_sources=empty), text)
        del wire['duration_days']
        with self.assertRaises(InvalidInput):
            parse(wire, text)
