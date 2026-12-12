"""Canonical start and source-bound fixed facts; public C wording, no live calls."""
from copy import deepcopy
from datetime import date
import json
from types import SimpleNamespace
import unittest
from jsonschema import Draft202012Validator,ValidationError
from cj_agent.lio_intake_start_schema import response_format
from cj_api.lio_national_intake import parse,fields_for,fixed_sources_complete,StartDateConflict,FixedTimezoneConflict
from cj_api.lio_city import CityReference
from cj_needs.domain import InvalidInput
import test_lio_national_execution as fixtures

ZH_FIXED='第一天我9:00–10:00要在酒店集合，这项安排已确定，保持不变'
EN_FIXED='On day 1 I have a fixed hotel meetup from 9 to 10 a.m.; keep it unchanged'


def sample(locale='zh',party=False):
    first='去成都玩三天' if locale=='zh' else 'Plan a three-day trip to Chengdu.'
    start='从明天开始' if locale=='zh' else 'Start tomorrow'
    fixed=ZH_FIXED if locale=='zh' else EN_FIXED
    follow=start+'。 '+fixed+('；酒店名称和位置尚未确定。' if locale=='zh' else '. The hotel name and location are not known yet.')
    texts=[first,follow]
    if party:texts.append('只有我一人，酒店集合也只有我本人参加。' if locale=='zh' else 'It is just me; the hotel meetup is also only for me.')
    turns=tuple(SimpleNamespace(text=t,question_day=date(2026,11,12)) for t in texts)
    def event(clock):return dict(date=dict(state='known',value='2026-11-13'),time=dict(state='known',value=clock),timezone=dict(state='missing'),place=dict(state='missing'))
    item=dict(item_id='hotel',kind='appointment',label='酒店集合' if locale=='zh' else 'hotel meetup',
        source_ref=dict(source_index=1,quote=fixed),detail_refs=[],applies_to=['self'],locked=dict(state='known',value=True),
        booking_status=dict(state='missing'),start=event('09:00'),end=event('10:00'))
    fields={'fixed_items':[item],'party_size':dict(state='missing')};sources=dict(start_date=[dict(source_index=1,quote=start)],
        duration_days=[dict(source_index=0,quote='三天' if locale=='zh' else 'three-day')])
    if party:
        fields['party_size']=dict(state='known',value=1);sources['party_size']=[dict(source_index=2,quote=texts[2])]
        item['detail_refs']=[dict(source_index=2,quote=texts[2])]
    value=dict(version='LIO-planning-intake.4',intent='plan',reply='请补充人数。',needs_tools=False,
        city=dict(query='成都' if locale=='zh' else 'Chengdu',normalized_name=None,province=None,source_index=0,quote=first),
        current_source_index=len(turns)-1,duration_days=3,start_date=dict(state='known',value='2026-11-13'),
        extraction=dict(version='LIO-execution-extraction.1',fields=fields,unresolved=[],long_term_requests=[]),field_sources=sources)
    return value,turns


CITY=CityReference('510100','成都市','四川省','成都市','city','Asia/Shanghai')


def checked(value,turns):
    Draft202012Validator(response_format(len(turns)-1)['json_schema']['schema']).validate(value)
    return parse(json.dumps(value),turns,version='LIO-planning-intake.4')


def prepared(intake,turns):return fields_for(intake,CITY,message_id='start-date',run_id='run-start',source_text='\n'.join(t.text for t in turns))[0]


class StartSchema(unittest.TestCase):
    def test_bilingual_start_and_explicit_self_fixed_item_save_with_unknown_party(self):
        for locale in ('zh','en'):
            with self.subTest(locale=locale):
                value,turns=sample(locale);original=deepcopy(value)
                intake=checked(value,turns);fields=prepared(intake,turns)
                self.assertEqual(fields['arrival']['date']['value'],'2026-11-13')
                self.assertEqual(fields['departure']['date']['value'],'2026-11-15')
                self.assertEqual(intake.sources['arrival.date'],value['field_sources']['start_date'])
                self.assertEqual(intake.extraction['fields']['fixed_items'][0]['description'],value['extraction']['fields']['fixed_items'][0]['source_ref']['quote'])
                self.assertEqual(value,original)
                legacy=fixtures.NationalExecution().envelope(turns[-1].text,start=None,party=None)
                published,events,_,_=fixtures.NationalExecution().run_intake(legacy,turns=turns,
                    previous=dict(authority='plan',status='needs_details'),model_output=value)
                self.assertEqual(len(published),1)
                self.assertEqual(published[0][3].fields['party_size'],{'state':'missing'})
                fixed,=published[0][3].fields['fixed_items']
                self.assertEqual(fixed['applies_to'],['self'])
                self.assertTrue(fixed['locked']['value'])
                self.assertFalse(any('几个人' in text or '哪天开始' in text for kind,text in events if kind=='text_delta'))

    def test_fixed_appointment_cannot_save_only_one_end_of_a_range_or_choice(self):
        for locale, expression, proposed, should_save in (
            ('zh', '第一至第十一天', '2026-11-23', False),
            ('zh', '第一至第十一天', '2026-11-13', False),
            ('zh', '第一天到第十一天', '2026-11-23', False),
            ('zh', '第十一天或第十二日', '2026-11-23', False),
            ('zh', '第十一天或第十一天', '2026-11-23', False),
            ('en', 'day 1 through 3', '2026-11-13', False),
            ('en', 'day 1 or 3', '2026-11-13', False),
            ('en', '1 through day 3', '2026-11-15', False),
            ('zh', '第十一天或第十二', '2026-11-23', False),
            ('zh', '第一～第十一天', '2026-11-23', False),
            ('zh', '第1~第十一天', '2026-11-23', False),
            ('zh', '第十一天或次日', '2026-11-23', False),
            ('zh', '次日或者第十一天', '2026-11-23', False),
            ('zh', '第十一天或另一天', '2026-11-23', False),
            ('en', 'day 1 or the 2nd day', '2026-11-13', False),
            ('en', 'the 2nd day or day 1', '2026-11-13', False),
            ('en', 'day 1 or the following day', '2026-11-13', False),
            ('zh', '第十一天上午或另一天上午', '2026-11-23', False),
            ('zh', '第十一天上午或隔天上午', '2026-11-23', False),
            ('zh', '第十一天的前一天', '2026-11-23', False),
            ('zh', '第十一天上午的前两天', '2026-11-23', False),
            ('zh', '第十一天的上午或者别的日期', '2026-11-23', False),
            ('en', 'day 1 in the morning or another date', '2026-11-13', False),
            ('en', 'the day before day 11', '2026-11-23', False),
            ('zh', '倒数第 2 天', '2026-11-14', False),
            ('zh', '倒数第二天', '2026-11-14', False),
            ('zh', '倒数第十一天', '2026-11-23', False),
            ('zh', '从行程结束往前数第十一天', '2026-11-23', False),
            ('zh', '第十一天前，', '2026-11-23', False),
            ('zh', '第十一天上午前，', '2026-11-23', False),
            ('zh', '第十一天左右，', '2026-11-23', False),
            ('zh', '大约在第十一天，', '2026-11-23', False),
            ('zh', '第十一天加一天，', '2026-11-23', False),
            ('en', 'day 2 from the end', '2026-11-14', False),
            ('en', 'around day 2', '2026-11-14', False),
            ('en', 'day 2 at the latest', '2026-11-14', False),
            ('zh', '第 2 天', '2026-11-14', True),
            ('zh', '第十一天前往酒店，', '2026-11-23', True),
            ('zh', '第一天到达酒店后，', '2026-11-13', True),
            ('zh', '第十一天上午', '2026-11-23', True),
            ('en', 'day 1 in the morning', '2026-11-13', True),
            ('zh', '第十一天', '2026-11-23', True),
            ('en', 'day 1', '2026-11-13', True),
            ('en', 'Day 1 - 09:00', '2026-11-13', True),
        ):
            with self.subTest(expression=expression, proposed=proposed):
                value, turns = sample(locale)
                duration = '14天' if locale == 'zh' else '14-day'
                source, = value['field_sources']['duration_days']
                turns[0].text = turns[0].text.replace(source['quote'], duration)
                value['city']['quote'] = turns[0].text
                source['quote'] = duration
                value['duration_days'] = 14
                item, = value['extraction']['fields']['fixed_items']
                marker = '第一天' if locale == 'zh' else 'day 1'
                ref = item['source_ref']
                original = ref['quote']
                if expression == 'Day 1 - 09:00':
                    ref['quote'] = 'On Day 1 - 09:00–10:00 I have a fixed hotel meetup; keep it unchanged'
                else:
                    ref['quote'] = original.replace(marker, expression)
                turns[1].text = turns[1].text.replace(original, ref['quote'])
                for edge in ('start', 'end'):
                    item[edge]['date']['value'] = proposed
                intake = checked(value, turns)
                fields = prepared(intake, turns)
                execution = fixtures.NationalExecution()
                legacy = execution.envelope(turns[-1].text, start=None, party=None)
                published, events, _, _ = execution.run_intake(
                    legacy, turns=turns, previous=dict(authority='plan', status='needs_details'),
                    model_output=value, locale=locale)
                self.assertEqual(len(published), int(should_save))
                self.assertEqual(fixed_sources_complete(intake, fields, turns, CITY), should_save)
                if should_save:
                    saved, = published[0][3].fields['fixed_items']
                    self.assertTrue(saved['locked']['value'])
                    self.assertEqual([saved[e]['date']['value'] for e in ('start', 'end')], [proposed, proposed])
                else:
                    answer = ''.join(text for kind, text in events if kind == 'text_delta')
                    self.assertIn('哪天' if locale == 'zh' else 'which day', answer)

    def test_a_model_quote_cannot_clip_the_modifier_out_of_an_ordinal(self):
        for prefix in ('倒数', '从行程结束往前数', '大约', '第一至', '另一日或'):
            with self.subTest(prefix=prefix):
                value, turns = sample('zh')
                item, = value['extraction']['fields']['fixed_items']
                ref = item['source_ref']
                ref['quote'] = ref['quote'].replace('第一天', '第二天')
                turns[1].text = turns[1].text.replace('第一天', prefix + '第二天')
                for edge in ('start', 'end'):
                    item[edge]['date']['value'] = '2026-11-14'
                intake = checked(value, turns)
                fields = prepared(intake, turns)
                execution = fixtures.NationalExecution()
                legacy = execution.envelope(turns[-1].text, start=None, party=None)
                published, events, _, _ = execution.run_intake(
                    legacy, turns=turns, previous=dict(authority='plan', status='needs_details'),
                    model_output=value)
                self.assertEqual(published, [])
                self.assertFalse(fixed_sources_complete(intake, fields, turns, CITY))
                self.assertIn('哪天', ''.join(text for kind, text in events if kind == 'text_delta'))

    def detail_day_case(self, messages, refs, proposed, primary):
        value, turns = sample()
        turns[0].text = value['city']['quote'] = '去成都玩14天'
        value['duration_days'] = 14
        value['field_sources']['duration_days'][0]['quote'] = '14天'
        item, = value['extraction']['fields']['fixed_items']
        turns[1].text = turns[1].text.replace(ZH_FIXED, primary)
        item['source_ref']['quote'] = primary
        turns += tuple(SimpleNamespace(text=text, question_day=date(2026, 11, 12)) for text in messages)
        value['current_source_index'] = len(turns) - 1
        item['detail_refs'] = [dict(source_index=index, quote=quote) for index, quote in refs]
        for edge in ('start', 'end'):
            item[edge]['date']['value'] = proposed
        intake = checked(value, turns)
        self.assertFalse(intake.fixed_detail_ambiguous)
        fields = prepared(intake, turns)
        return value, turns, intake, fields

    def check_detail_day(self, messages, refs, expected, proposed='2026-11-14', primary=ZH_FIXED.removeprefix('第一天')):
        value, turns, intake, fields = self.detail_day_case(messages, refs, proposed, primary)
        execution = fixtures.NationalExecution()
        legacy = execution.envelope(turns[-1].text, start=None, party=None)
        published, events, _, _ = execution.run_intake(
            legacy, turns=turns, previous=dict(authority='plan', status='needs_details'), model_output=value)
        self.assertEqual(len(published), int(expected))
        self.assertEqual(fixed_sources_complete(intake, fields, turns, CITY), expected)
        if expected:
            saved, = published[0][3].fields['fixed_items']
            self.assertTrue(saved['locked']['value'])
            self.assertEqual([saved[e]['date']['value'] for e in ('start', 'end')], [proposed, proposed])
        else:
            self.assertIn('哪天', ''.join(text for kind, text in events if kind == 'text_delta'))

    def test_date_in_a_later_detail_must_be_whole_in_its_own_message(self):
        day = '第 2 天酒店集合'
        for message, quote, expected, proposed in (
            ('倒数' + day, day, False, '2026-11-14'),
            ('倒数' + day, '倒数' + day, False, '2026-11-14'),
            (day, day, True, '2026-11-14'),
            ('酒店集合在第十一天前，时间不变', '酒店集合在第十一天', False, '2026-11-23'),
            ('酒店集合在第十一天', '酒店集合在第十一天', True, '2026-11-23'),
            (day + '。倒数' + day, day, False, '2026-11-14'),
        ):
            with self.subTest(message=message, quote=quote):
                self.check_detail_day([message], [(2, quote)], expected, proposed)

    def test_literal_detail_date_cannot_lose_a_qualifier_at_the_source_boundary(self):
        quote = '酒店集合在2026-11-14'
        for message, expected in ((quote, True), (quote + '前', False)):
            with self.subTest(message=message):
                _, turns, intake, fields = self.detail_day_case(
                    [message], [(2, quote)], '2026-11-14', ZH_FIXED.removeprefix('第一天'))
                self.assertEqual(fixed_sources_complete(intake, fields, turns, CITY), expected)

    def test_date_detail_bindings_do_not_borrow_context_from_another_ref(self):
        day = '第 2 天酒店集合'
        clock = '酒店集合09:00到10:00'
        person = '酒店集合本人参加'
        for messages, refs, expected in (
            ([day, '倒数' + day], [(3, day)], False),
            ([day, '倒数' + day], [(2, day)], False),
            ([day, '倒数' + day], [(2, day), (3, day)], False),
            ([day, '酒店集合在第十一天前，时间不变'], [(2, day), (3, '酒店集合')], False),
            (['倒数' + day, day], [(2, day)], False),
            (['倒数' + day, day], [(3, day)], True),
            ([person, '倒数' + day], [(2, person), (3, day)], False),
            (['倒数' + day, person], [(3, person), (2, day)], False),
            ([day, '第3天酒店集合'], [(2, day), (3, '第3天酒店集合')], False),
            ([day, '只有我一人，' + person], [(2, day), (3, person)], True),
            (['时间不变，' + clock, day], [(2, clock), (3, day)], True),
        ):
            with self.subTest(messages=messages, refs=refs):
                self.check_detail_day(messages, refs, expected)

    def test_uncited_date_changes_for_the_same_meetup_block_the_old_save(self):
        day = '第 2 天酒店集合'
        person = '酒店集合本人参加'
        for later, expected in (
            ('倒数第 2 天，酒店集合', False),
            ('酒店集合在第 3 天，不是第 2 天', False),
            ('更正：第 3 天酒店集合。酒店集合本人参加', False),
            ('酒店集合本人参加。更正：第 3 天酒店集合', False),
            ('酒店集合在第3天', False),
            ('酒店集合是第3天，时间仍为9点', False),
            ('博物馆安排在第三天，酒店集合本人参加', True),
            ('酒店集合本人参加，第三天去博物馆', True),
            ('第 3 天去博物馆。酒店集合本人参加', True),
            ('第 3 天去博物馆，酒店集合本人参加', True),
            ('第三天在机场集合', True),
            ('我朋友另有一场酒店集合在第三天', True),
            ('酒店集合时间仍为09:00–10:00', True),
            ('酒店集合由我本人参加', True),
            ('酒店集合，09:00–10:00，只有我参加', True),
            ('酒店集合本人参加，机场集合改在第三天', True),
            ('第3天参观博物馆，酒店集合时间仍为9点', True),
            ('第三天上午9点去博物馆，酒店集合本人参加', True),
            ('酒店集合本人参加 — 第三天上午九点去博物馆', True),
            ('酒店集合时间不变，第三天上午09:00–10:00去博物馆', True),
            ('我第三天去博物馆。酒店集合本人参加', True),
            ('酒店集合，我朋友另有一场酒店集合在第三天', True),
        ):
            with self.subTest(later=later):
                refs = [(2, day)]
                if person in later:
                    refs.append((3, person))
                self.check_detail_day([day, later], refs, expected)

    def test_corrections_survive_unrelated_turns_and_the_latest_clear_source_can_be_used(self):
        old, new = '第 2 天酒店集合', '第 3 天酒店集合'
        more = '继续规划'
        self.check_detail_day([old, new, more], [(2, old)], False)
        self.check_detail_day([old, new, more], [(3, new)], True, proposed='2026-11-15')
        self.check_detail_day([old + '。更正：酒店集合在第3天'], [(2, old)], False)
        self.check_detail_day(['酒店集合在第 3 天'], [], False,
                              primary=ZH_FIXED.replace('第一天', '第二天'))

    def test_a_date_change_with_an_omitted_subject_cannot_restore_the_old_meetup(self):
        day = '第 2 天酒店集合'
        for change in ('推迟一天', '改到第三天了', '改到第三天上午9点', '改到第三天上午09:00–10:00',
                       '改到第三天', '改到第三天上午9:00'):
            for separator in ('', '，', ',', '，时间不变，', '；', '。', '\n'):
                changed = '酒店集合' + separator + change
                with self.subTest(changed=changed):
                    value, turns, intake, fields = self.detail_day_case(
                        [day, changed], [(2, day)], '2026-11-14', ZH_FIXED.removeprefix('第一天'))
                    execution = fixtures.NationalExecution()
                    legacy = execution.envelope(changed, start=None, party=None)
                    published, events, _, _ = execution.run_intake(
                        legacy, turns=turns, previous=dict(authority='plan', status='plan_preview'), model_output=value)
                    self.assertEqual(published, [])
                    self.assertFalse(fixed_sources_complete(intake, fields, turns, CITY))
                    self.assertIn('哪天', ''.join(text for kind, text in events if kind == 'text_delta'))

    def test_uncited_end_of_the_same_statement_keeps_the_event_subject(self):
        day = '第 2 天酒店集合'
        for tail, accepted in (('；改到第三天了', False), ('；推迟一天', False),
                               ('；时间仍是9点', True), ('；第三天参观博物馆', True)):
            with self.subTest(tail=tail):
                value, turns, intake, fields = self.detail_day_case(
                    [day + tail], [(2, day)], '2026-11-14', ZH_FIXED.removeprefix('第一天'))
                execution = fixtures.NationalExecution()
                published, _, _, _ = execution.run_intake(
                    execution.envelope(turns[-1].text, start=None, party=None), turns=turns,
                    previous=dict(authority='plan', status='plan_preview'), model_output=value)
                self.assertEqual(fixed_sources_complete(intake, fields, turns, CITY), accepted)
                self.assertEqual(len(published), int(accepted))

    def test_calendar_corrections_after_a_plan_preview_cannot_save_a_stale_day(self):
        day = '第 2 天酒店集合'
        for changed in ('酒店集合改在11月15日', '酒店集合改到明天', '酒店集合日期待定', '酒店集合推迟一天',
                        '酒店集合改到第 3 天', '酒店集合移到周五', '酒店集合，改到第三天',
                        '酒店集合，酒店安排改到第三天', '酒店集合，去掉原来第二天的安排，改在第三天',
                        '更正：酒店集合改到第三天。酒店集合09:00到10:00'):
            with self.subTest(changed=changed):
                value, turns, intake, fields = self.detail_day_case(
                    [day, changed], [(2, day)], '2026-11-14', ZH_FIXED.removeprefix('第一天'))
                self.assertFalse(fixed_sources_complete(intake, fields, turns, CITY))
                execution = fixtures.NationalExecution()
                legacy = execution.envelope(changed, start=None, party=None)
                published, events, _, _ = execution.run_intake(
                    legacy, turns=turns, previous=dict(authority='plan', status='plan_preview'), model_output=value)
                self.assertEqual(published, [])
                self.assertIn('哪天', ''.join(text for kind, text in events if kind == 'text_delta'))

    def test_one_shared_change_invalidates_every_named_activity_in_partial_save(self):
        from itertools import permutations
        from unittest.mock import patch
        import os
        from cj_api.lio_national_intake import split_fixed
        from test_lio_fixed_partial import PartialSave, SWITCH

        labels = ('酒店集合', '机场集合', '博物馆集合')
        cases = [
            ('酒店集合、机场集合、博物馆集合中只把机场集合改到第三天', [0, 2]),
            ('酒店集合、机场集合改到第三天', [2]),
            ('更正：机场集合、酒店集合都改到第三天', [2]),
            ('酒店集合本人参加，机场集合改到第三天', [0, 2]),
            ('机场集合改到第三天，酒店集合本人参加', [0, 2]),
            ('酒店集合、机场集合都改到第三天，博物馆集合时间不变', [2]),
            ('酒店集合时间不变，机场集合、博物馆集合都改到第一天', [0]),
            ('酒店集合、机场集合都是上午九点，博物馆集合本人参加', [0, 1, 2]),
            ('我朋友另有一场酒店集合在第三天。机场集合由我参加', [0, 1, 2]),
        ]
        for first, second in permutations(labels[:2]):
            for link, action in (('、', '都改到第三天'), ('和', '都改到第三天'), ('，', '，两个都改到第三天')):
                cases.append((first + link + second + action, [2]))
        for order in permutations(labels):
            cases.append(('、'.join(order) + '都推迟一天', []))
            cases.append(('，'.join(order) + '，全部改到第二天', []))

        value, turns = sample()
        items = value['extraction']['fields']['fixed_items']
        for i, label in enumerate(labels[1:], 1):
            item = deepcopy(items[0])
            item.update(item_id='event-' + str(i), label=label)
            quote = ZH_FIXED.replace('酒店集合', label).replace('第一天', ('第二天', '第三天')[i-1])
            item['source_ref']['quote'] = quote
            for edge in ('start', 'end'):
                item[edge]['date']['value'] = ('2026-11-14', '2026-11-15')[i-1]
            items.append(item)
            turns[1].text += quote + '。'
        value['current_source_index'] = 2
        execution = fixtures.NationalExecution()
        for changed, expected in cases:
            with self.subTest(changed=changed):
                messages = (*turns, SimpleNamespace(text=changed, question_day=turns[1].question_day))
                intake = checked(value, messages)
                fields = prepared(intake, messages)
                original_ok = fixed_sources_complete(intake, fields, messages, CITY)
                kept, pending, uncovered = split_fixed(intake, fields, messages, CITY)
                with patch.dict(os.environ, SWITCH), PartialSave().patched():
                    published, _, _, _ = execution.run_intake(
                        execution.envelope(changed, start=None, party=None), turns=messages,
                        previous=dict(authority='plan', status='plan_preview'), model_output=value)
                self.assertEqual(len(published), 1)
                saved = published[0][3].fields.get('fixed_items', [])
                self.assertEqual([item['description'] for item in saved],
                                 [items[i]['source_ref']['quote'] for i in expected])
                self.assertEqual(kept, expected)
                self.assertEqual(original_ok, len(expected) == len(items))
                self.assertEqual(len(pending), len(items) - len(expected))
                self.assertFalse(uncovered)

    def test_another_event_in_the_change_need_not_appear_in_the_proposed_plan(self):
        day = '第 2 天酒店集合'
        for changed in ('酒店集合、机场集合都改到第三天', '机场集合、酒店集合都改到第三天',
                        '酒店集合，机场集合，两个都改到第三天', '酒店集合和机场集合都改到第三天',
                        '酒店集合、机场集合改到第三天', '酒店集合、机场集合、博物馆集合都改到第三天'):
            with self.subTest(changed=changed):
                value, turns, intake, fields = self.detail_day_case(
                    [day, changed], [(2, day)], '2026-11-14', ZH_FIXED.removeprefix('第一天'))
                execution = fixtures.NationalExecution()
                published, events, _, _ = execution.run_intake(
                    execution.envelope(changed, start=None, party=None), turns=turns,
                    previous=dict(authority='plan', status='plan_preview'), model_output=value)
                self.assertEqual(published, [])
                self.assertFalse(fixed_sources_complete(intake, fields, turns, CITY))
                self.assertIn('哪天', ''.join(text for kind, text in events if kind == 'text_delta'))

    def test_partial_save_only_withholds_the_arrangement_with_a_date_conflict(self):
        from cj_api.lio_national_intake import keep_fixed, split_fixed
        value, turns = sample()
        items = value['extraction']['fields']['fixed_items']
        other = deepcopy(items[0])
        other['item_id'] = 'airport'
        other['label'] = '机场集合'
        other['source_ref']['quote'] = ZH_FIXED.replace('酒店集合', '机场集合')
        items.append(other)
        turns[1].text += other['source_ref']['quote'] + '。'
        turns += (SimpleNamespace(text='机场集合在第三天。酒店集合我参加。', question_day=turns[-1].question_day),)
        value['current_source_index'] = 2
        intake = checked(value, turns)
        fields = prepared(intake, turns)
        kept, pending, uncovered = split_fixed(intake, fields, turns, CITY)
        self.assertEqual(kept, [0])
        self.assertEqual(pending, [other['source_ref']['quote']])
        self.assertFalse(uncovered)
        for index in (0, 1):
            reduced = keep_fixed(intake, [index])
            self.assertEqual(fixed_sources_complete(reduced, prepared(reduced, turns), turns, CITY,
                                                    check_coverage=False), index == 0)

    def test_a_missing_message_after_an_older_fixed_source_blocks_save(self):
        day = '第 2 天酒店集合'
        value, turns, _, _ = self.detail_day_case(
            [day, '继续规划'], [(2, day)], '2026-11-14', ZH_FIXED.removeprefix('第一天'))
        execution = fixtures.NationalExecution()
        legacy = execution.envelope(turns[-1].text, start=None, party=None)
        published, events, _, _ = execution.run_intake(
            legacy, turns=turns, previous=dict(authority='plan', status='needs_details'),
            model_output=value, message_sequence=len(turns) + 1)
        self.assertEqual(published, [])
        self.assertIn('哪天', ''.join(text for kind, text in events if kind == 'text_delta'))

    def test_english_group_scope_survives_word_order_and_partial_extraction(self):
        import os
        from unittest.mock import patch
        from cj_api.lio_national_intake import split_fixed
        from test_lio_fixed_partial import PartialSave, SWITCH

        labels = ('hotel meetup', 'airport meetup')
        cases = []
        for first, last in (labels, labels[::-1]):
            pair = f'the {first} and the {last}'
            cases.extend([
                (f'Both {pair} moved to day 3.', []),
                (f'The {first} and the {last} both moved to day 3.', []),
                (f'The {first} and the {last} moved to day 3.', []),
                (f'Both the {first}, the {last} moved to day 3.', []),
                (f'Both {pair} are still at 9 am.', list(labels)),
                (f'Both {pair}, the museum visit is on day 3.', list(labels)),
                (f'The {first} is unchanged, day 3 is for the {last}.', [first]),
                (f'The {first} is unchanged, the {last} is on day 3.', [first]),
                (f'The {first} is unchanged and the {last} moved to day 3.', [first]),
                (f'The {first} and only the {last} moved to day 3.', [first]),
                (f'Of {pair}, only the {last} moved to day 3.', [first]),
            ])

        execution = fixtures.NationalExecution()
        for partial in (False, True):
            value, turns = sample('en')
            items = value['extraction']['fields']['fixed_items']
            if partial:
                airport = deepcopy(items[0])
                airport.update(item_id='airport', label=labels[1])
                quote = EN_FIXED.replace(labels[0], labels[1]).replace('day 1', 'day 2')
                airport['source_ref']['quote'] = quote
                for edge in ('start', 'end'):
                    airport[edge]['date']['value'] = '2026-11-14'
                items.append(airport)
                turns[1].text += ' ' + quote + '.'
            value['current_source_index'] = 2
            for message, unchanged in cases:
                with self.subTest(message=message, partial=partial):
                    messages = (*turns, SimpleNamespace(text=message, question_day=turns[1].question_day))
                    intake = checked(value, messages)
                    fields = prepared(intake, messages)
                    expected = [i for i, item in enumerate(items) if item['label'] in unchanged]
                    enabled = SWITCH if partial else {'CJ_LIO_FIXED_PARTIAL_SAVE': '0'}
                    with patch.dict(os.environ, enabled), PartialSave().patched():
                        published, events, _, _ = execution.run_intake(
                            execution.envelope(message, start=None, party=None), turns=messages,
                            previous=dict(authority='plan', status='plan_preview'), model_output=value, locale='en')
                    if not partial and not expected:
                        self.assertEqual(published, [])
                        self.assertIn('which day', ''.join(t for kind, t in events if kind == 'text_delta'))
                    else:
                        self.assertEqual(len(published), 1)
                        saved = published[0][3].fields.get('fixed_items', [])
                        self.assertEqual([(item['description'], item['start']['date']['value']) for item in saved],
                                         [(items[i]['source_ref']['quote'], items[i]['start']['date']['value'])
                                          for i in expected])
                    self.assertEqual(fixed_sources_complete(intake, fields, messages, CITY), len(expected) == len(items))
                    self.assertEqual(split_fixed(intake, fields, messages, CITY)[0], expected)

    def test_english_meetup_corrections_are_checked_even_if_the_model_omits_them(self):
        for message, expected in (
            ('Correction: move the HOTEL MEETUP to day 3, not day 1.', False),
            ('Day 3, hotel meetup.', False),
            ('The hotel meetup will be on Friday.', False),
            ('Day 3 is for the museum. I will attend the hotel meetup.', True),
            ('The museum visit is on day 3, and the hotel meetup is still at 09:00.', True),
            ('The hotel meetup is at 9:00 a.m.', True),
            ('My friend has a separate hotel meetup on day 3.', True),
            ('The hotel meetup time is still 9-10 am.', True),
            ('The hotel meetup moves back two days.', False),
            ('The hotel meetup, postponed by a day.', False),
            ('The hotel meetup and airport meetup both moved to day 3.', False),
            ('Airport meetup, hotel meetup, both postponed by one day.', False),
            ('Hotel meetup, now on day 3 at 9 am.', False),
            ('Hotel meetup, the time is unchanged, moved to day 3.', False),
            ('The hotel meetup, 09:00–10:00, only me.', True),
            ('Hotel meetup, I am attending. The museum visit is on day 3.', True),
            ('The hotel meetup is at 09:00-10:00.', True),
            ('The hotel-meetup is now on day 2.', False),
        ):
            with self.subTest(message=message):
                value, turns = sample('en')
                turns += (SimpleNamespace(text=message, question_day=date(2026, 11, 12)),)
                value['current_source_index'] = 2
                intake = checked(value, turns)
                fields = prepared(intake, turns)
                execution = fixtures.NationalExecution()
                legacy = execution.envelope(message, start=None, party=None)
                published, events, _, _ = execution.run_intake(
                    legacy, turns=turns, previous=dict(authority='plan', status='plan_preview'),
                    model_output=value, locale='en')
                self.assertEqual(len(published), int(expected))
                self.assertEqual(fixed_sources_complete(intake, fields, turns, CITY), expected)
                if not expected:
                    self.assertIn('which day', ''.join(text for kind, text in events if kind == 'text_delta'))

    def test_a_later_detail_cannot_hide_a_date_change_by_citing_only_the_participant(self):
        quote = '酒店集合本人参加'
        primary = '第二天' + ZH_FIXED.removeprefix('第一天')
        for message, expected in (('第三天' + quote, False), ('参加人确认，' + quote, True)):
            with self.subTest(message=message):
                self.check_detail_day([message], [(2, quote)], expected, primary=primary)

    def test_person_answer_then_fixed_source_and_missing_timezone_compile_without_invention(self):
        for locale in ('zh','en'):
            value,turns=sample(locale,True);intake=checked(value,turns);fields=prepared(intake,turns)
            self.assertTrue(fixed_sources_complete(intake,fields,turns,CITY))
            fixed,=fields['fixed_items']
            self.assertEqual((fixed['start']['time']['value'],fixed['end']['time']['value']),('09:00','10:00'))
            self.assertEqual(fixed['start']['timezone'],dict(state='known',value='Asia/Shanghai'))
            self.assertEqual(fixed['booking_status'],dict(state='missing'))
            legacy=fixtures.NationalExecution().envelope(turns[-1].text,start=None,party=None)
            published,_,_,_=fixtures.NationalExecution().run_intake(legacy,turns=turns,
                previous=dict(authority='plan',status='needs_details'),model_output=value)
            self.assertEqual(len(published),1)

    def test_start_requires_its_own_source_and_cannot_reanchor_on_person_answer_day(self):
        value,turns=sample('en',True)
        turns=(*turns[:-1],SimpleNamespace(text=turns[-1].text,question_day=date(2026,11,13)))
        self.assertEqual(checked(value,turns).start_date['value'],'2026-11-13')
        value['start_date']['value']='2026-11-14'
        with self.assertRaises(InvalidInput):parse(json.dumps(value),turns,version='LIO-planning-intake.4')
        value,turns=sample();value['field_sources'].pop('start_date')
        with self.assertRaises(InvalidInput):parse(json.dumps(value),turns,version='LIO-planning-intake.4')

    def test_missing_canonical_start_is_not_inferred_from_known_arrival_or_fixed_dates(self):
        value,turns=sample('zh',True);value['start_date']={'state':'missing'}
        value['extraction']['fields']['arrival']={k:dict(state='missing') for k in ('date','time','timezone','place')}
        value['extraction']['fields']['arrival']['date']=dict(state='known',value='2026-11-13')
        value['field_sources']['arrival.date']=value['field_sources']['start_date'];value['field_sources'].pop('start_date')
        legacy=fixtures.NationalExecution().envelope(turns[-1].text,start=None,party=None)
        published,events,_,_=fixtures.NationalExecution().run_intake(legacy,turns=turns,
            previous=dict(authority='plan',status='needs_details'),model_output=value)
        self.assertEqual(published,[])
        reply=''.join(text for kind,text in events if kind=='text_delta')
        self.assertIn('第3天',reply);self.assertNotIn('2026-11-13',reply)
        self.assertNotIn('从这天开始吗',reply)

    def test_conflicting_arrival_asks_and_does_not_overwrite_or_register(self):
        value,turns=sample('zh',True);value['extraction']['fields']['arrival']={k:dict(state='missing') for k in ('date','time','timezone','place')}
        value['extraction']['fields']['arrival']['date']=dict(state='known',value='2026-11-12')
        value['field_sources']['arrival.date']=[dict(source_index=1,quote='从明天开始')]
        # Keep the contradictory arrival explicitly grounded in its own prior statement.
        turns=(turns[0],SimpleNamespace(text=turns[1].text+' 到达日是2026-11-12。',question_day=turns[1].question_day),turns[2])
        value['field_sources']['arrival.date']=[dict(source_index=1,quote='2026-11-12')]
        intake=checked(value,turns)
        with self.assertRaises(StartDateConflict):prepared(intake,turns)
        legacy=fixtures.NationalExecution().envelope(turns[-1].text,start=None,party=None)
        published,events,_,_=fixtures.NationalExecution().run_intake(legacy,turns=turns,
            previous=dict(authority='plan',status='needs_details'),model_output=value)
        self.assertEqual(published,[])
        self.assertTrue(any('开始日与已给的到达日不同' in text for kind,text in events if kind=='text_delta'))

    def test_fixed_source_label_and_item_detail_association_are_independent_guards(self):
        value,turns=sample('zh',True)
        bad=deepcopy(value);bad['extraction']['fields']['fixed_items'][0]['source_ref']['source_index']=0
        with self.assertRaises(InvalidInput):parse(json.dumps(bad),turns,version='LIO-planning-intake.4')
        bad=deepcopy(value);bad['extraction']['fields']['fixed_items'][0]['label']='未提供的酒店'
        with self.assertRaises(InvalidInput):parse(json.dumps(bad),turns,version='LIO-planning-intake.4')
        unclear=deepcopy(value);unclear['extraction']['fields']['fixed_items'][0]['detail_refs']=[dict(source_index=2,quote='只有我一人')]
        self.assertTrue(checked(unclear,turns).fixed_detail_ambiguous)
        legacy=fixtures.NationalExecution().envelope(turns[-1].text,start=None,party=None)
        published,events,_,_=fixtures.NationalExecution().run_intake(legacy,turns=turns,
            previous=dict(authority='plan',status='needs_details'),model_output=unclear)
        self.assertEqual(published,[])
        self.assertTrue(any('针对哪一项' in text for kind,text in events if kind=='text_delta'))

    def test_missing_zone_is_derived_but_explicit_unknown_or_conflicting_zone_is_not(self):
        for state in ('unknown','uncertain'):
            value,turns=sample('zh',True)
            zone=dict(state=state,**({'note':'timezone not settled'} if state=='uncertain' else {}))
            value['extraction']['fields']['fixed_items'][0]['start']['timezone']=zone
            intake=checked(value,turns)
            with self.assertRaises(FixedTimezoneConflict):prepared(intake,turns)
            self.assertEqual(intake.extraction['fields']['fixed_items'][0]['start']['timezone'],zone)
        for marker in ('America/Los_Angeles','UTC+8','CST','CET','CEST','EET','EEST','HKT','SGT','XYZ timezone'):
            value,turns=sample('zh',True);ref=value['extraction']['fields']['fixed_items'][0]['source_ref'];old=ref['quote'];ref['quote']+=' '+marker
            turns=(turns[0],SimpleNamespace(text=turns[1].text.replace(old,ref['quote'],1),question_day=turns[1].question_day),turns[2])
            with self.assertRaises(FixedTimezoneConflict):prepared(checked(value,turns),turns)

    def test_explicit_offsets_zulu_or_unknown_clock_zone_never_default_to_destination(self):
        for suffix in (' (+01:00)',' (+0100)',' Z',' z',' XYZ','（+01:00）','（+0100）','（XYZ）','（＋０１：００）','（−01:00）'):
            with self.subTest(suffix=suffix):
                value,turns=sample('zh',True);ref=value['extraction']['fields']['fixed_items'][0]['source_ref'];old=ref['quote']
                ref['quote']=old.replace('9:00–10:00','9:00–10:00'+suffix)
                turns=(turns[0],SimpleNamespace(text=turns[1].text.replace(old,ref['quote'],1),question_day=turns[1].question_day),turns[2])
                with self.assertRaises(FixedTimezoneConflict):prepared(checked(value,turns),turns)
        value,turns=sample('en',True)
        self.assertTrue(fixed_sources_complete(checked(value,turns),prepared(checked(value,turns),turns),turns,CITY))

    def test_clock_or_locked_marker_omission_cannot_publish_after_compilation(self):
        value,turns=sample('zh',True);value['extraction']['fields']['fixed_items'][0]['start']['time']['value']='08:00'
        intake=checked(value,turns);self.assertFalse(fixed_sources_complete(intake,prepared(intake,turns),turns,CITY))
        value,turns=sample('zh',True)
        other='第二天全体午餐已预订12:00到13:00，不可更改'
        turns=(turns[0],SimpleNamespace(text=turns[1].text+' '+other,question_day=turns[1].question_day),turns[2])
        intake=checked(value,turns);self.assertFalse(fixed_sources_complete(intake,prepared(intake,turns),turns,CITY))

    def test_source_bound_extraction_version_is_explicit_and_nonexecution_start_is_null(self):
        value,turns=sample();value['extraction']['version']='NEEDS-extraction.1'
        with self.assertRaises(InvalidInput):parse(json.dumps(value),turns,version='LIO-planning-intake.4')
        value,turns=sample();value.update(intent='discuss',extraction=None,duration_days=None,field_sources={},start_date=None)
        self.assertIsNone(checked(value,turns).start_date)
        value['start_date']={'state':'missing'}
        with self.assertRaises(ValidationError):Draft202012Validator(response_format(1)['json_schema']['schema']).validate(value)
        with self.assertRaises(InvalidInput):parse(json.dumps(value),turns,version='LIO-planning-intake.4')


    def test_one_primary_cannot_merge_two_distinct_locked_commitments(self):
        for joiner in ('；','，并且',' and also ', '、然后'):
            with self.subTest(joiner=joiner):
                value,turns=sample('zh',True);first=value['extraction']['fields']['fixed_items'][0]['source_ref']['quote']
                second='第一天我9:00–10:00要在博物馆集合，这项安排已确定，保持不变'
                combined=first+joiner+second
                turns=(turns[0],SimpleNamespace(text=turns[1].text.replace(first,combined,1),question_day=turns[1].question_day),turns[2])
                value['extraction']['fields']['fixed_items'][0]['source_ref']['quote']=combined
                intake=checked(value,turns)
                self.assertFalse(fixed_sources_complete(intake,prepared(intake,turns),turns,CITY))

    def test_generic_detail_cannot_authorize_two_primary_arrangements(self):
        value,turns=sample('zh',True)
        a='第一天我在酒店甲集合，这项安排已确定，保持不变'
        b='第二天我在酒店乙集合，这项安排已确定，保持不变'
        detail='集合本人09:00到10:00'
        texts=[turns[0].text,'从明天开始。'+a+'；'+b,'只有我一人。'+detail]
        turns=tuple(SimpleNamespace(text=t,question_day=date(2026,11,12)) for t in texts)
        item=value['extraction']['fields']['fixed_items'][0]
        items=[]
        for n,quote in enumerate((a,b)):
            fixed=deepcopy(item);fixed.update(item_id='hotel-'+str(n),label='集合',source_ref=dict(source_index=1,quote=quote),
                detail_refs=[dict(source_index=2,quote=detail)])
            for edge in ('start','end'):fixed[edge]['date']['value']='2026-11-'+str(13+n)
            items.append(fixed)
        value['extraction']['fields']['fixed_items']=items
        value['field_sources']['party_size']=[dict(source_index=2,quote='只有我一人')]
        self.assertTrue(checked(value,turns).fixed_detail_ambiguous)
        legacy=fixtures.NationalExecution().envelope(texts[-1],start=None,party=None)
        published,events,_,_=fixtures.NationalExecution().run_intake(legacy,turns=turns,
            previous=dict(authority='plan',status='needs_details'),model_output=value)
        self.assertEqual(published,[])
        self.assertTrue(any('针对哪一项' in text for kind,text in events if kind=='text_delta'))
        # Distinct original names and explicitly named details resolve both.
        da='酒店甲集合本人09:00到10:00';db='酒店乙集合本人09:00到10:00'
        turns=(*turns[:-1],SimpleNamespace(text='只有我一人。'+da+'；'+db,question_day=date(2026,11,12)))
        for fixed,label,quote in zip(items,('酒店甲集合','酒店乙集合'),(da,db)):
            fixed['label']=label;fixed['detail_refs']=[dict(source_index=2,quote=quote)]
        intake=checked(value,turns)
        self.assertFalse(intake.fixed_detail_ambiguous)
        self.assertTrue(fixed_sources_complete(intake,prepared(intake,turns),turns,CITY))
