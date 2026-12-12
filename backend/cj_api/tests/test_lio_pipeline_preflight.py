"""Pure complete-graph sizing, never a provider or source-authority fixture."""
from copy import deepcopy
from pathlib import Path
import json
import unittest

from cj_api.lio_plan_understanding import PlanFieldProjection
from cj_api.lio_pipeline_preflight import preflight_document,fixed_day_map,admit_city_lookup
from cj_api.lio_pipeline_document import representation_size
from cj_api.lio_pipeline_skeleton import recipes,parse_skeleton,CapacityExceeded
from cj_feasibility.rich_edges import activity_windows
from cj_needs.domain import InvalidInput
from cj_trip.domain import packed
from cj_trip.structured_v4 import validate_document
from test_lio_pipeline_skeleton import proposal

ROOT=Path(__file__).resolve().parents[3]
RETAINED=json.loads((ROOT/'contracts/trip/structured-examples.4.json').read_bytes())['cases']['protected_fixed']['content']


def projection(fields=None,start=None):
    return PlanFieldProjection({}if fields is None else fields,{},
        dict(state='missing')if start is None else dict(state='known',value=start),{})


def fixed():
    def event():return dict(date=dict(state='missing'),time=dict(state='unknown'),
        timezone=dict(state='missing'),place=dict(state='missing'))
    return dict(item_id='fixed-data-fixture',kind='appointment',description='第二天固定集合',
        applies_to=['self'],locked=dict(state='known',value=True),booking_status=dict(state='missing'),
        start=event(),end=event())


class CompleteGraphPreflight(unittest.TestCase):
    def test_capacity_failure_happens_before_city_dispatch(self):
        calls=[]
        class Resolver:
            def resolve_city(self,query):calls.append(query);return {'status':'resolved'}
        for days,accepted in ((3,True),(12,False)):
            edges=activity_windows(days)
            expected=recipes(days,'moderate',light_first=True,light_last=True)
            skeleton=parse_skeleton(packed(proposal(expected)),expected,id_prefix='admission')
            calls.clear()
            if accepted:
                size,result=admit_city_lookup(skeleton,projection(),edges,Resolver(),
                    query={'query':'Beijing'},id_prefix='admission',locale='en',retained=None)
                self.assertEqual(len(calls),1)
                self.assertEqual(size[:2],(14,11))
            else:
                with self.assertRaises(CapacityExceeded):
                    admit_city_lookup(skeleton,projection(),edges,Resolver(),query={'query':'Beijing'},
                        id_prefix='admission',locale='en',retained=None)
                self.assertEqual(calls,[])

    def build(self,days=3,fields=None,*,start=None,retained=None):
        edges=activity_windows(days)
        expected=recipes(days,'moderate',light_first=edges.first_unknown_recipe,light_last=edges.last_unknown_morning)
        skeleton=parse_skeleton(packed(proposal(expected)),expected,id_prefix='full-preflight')
        return preflight_document(skeleton,projection(fields,start),edges,id_prefix='full-preflight',
            locale='en',retained=retained)

    def test_full_graph_counts_every_hotel_anchor_and_never_invents_a_city_zone_or_calendar(self):
        value=self.build();validate_document(value)
        self.assertEqual(representation_size(value)[:2],(14,11))
        self.assertEqual(sum(item['kind']=='hotel'for item in value['items']),6)
        self.assertEqual(value['calendar'],dict(state='undated'))
        self.assertTrue(all('date'not in day for day in value['days']))
        self.assertTrue(all(item['schedule']['start']['timezone']==dict(state='unknown')for item in value['items']))
        self.assertTrue(all(item['place']['state']=='unconfirmed'for item in value['items']))

    def test_both_explicit_transfer_endpoints_are_counted_without_pickup_time_or_booking_defaults(self):
        fields={edge:dict(place=dict(state='known',value=name))for edge,name in
            (('arrival','北京首都机场'),('departure','北京南站'))}
        before=deepcopy(fields);value=self.build(fields=fields)
        self.assertEqual(representation_size(value)[:2],(16,13))
        transfers=[item for item in value['items']if item['kind']=='transport']
        self.assertEqual([item['place']['name_zh']for item in transfers],['北京首都机场','北京南站'])
        self.assertTrue(all(item['schedule']['start']['time']==dict(state='unknown')for item in transfers))
        self.assertTrue(all(item['fixed']==dict(state='known',value=False)for item in transfers))
        self.assertEqual(fields,before)
        for state in ('missing','unknown','uncertain'):
            fields={'arrival':dict(place=dict(state=state,**({'note':'待定'}if state=='uncertain'else{})))}
            self.assertEqual(representation_size(self.build(fields=fields))[:2],(14,11))

    def test_complete_fixed_row_is_decorated_and_keeps_its_original_unknowns(self):
        item=fixed();before=deepcopy(item);value=self.build(fields={'fixed_items':[item]})
        self.assertEqual(representation_size(value)[:2],(15,12))
        actual=next(row for row in value['items']if row['id']==item['item_id'])
        self.assertEqual(actual['schedule']['start']['day_index'],2)
        self.assertEqual(actual['schedule']['start']['timezone'],dict(state='missing'))
        self.assertEqual(actual['schedule']['start']['time'],dict(state='unknown'))
        self.assertEqual(actual['kind'],'free_time')
        self.assertIn('place',actual);self.assertIn('reason_refs',actual)
        self.assertEqual(item,before)

    def test_retained_rich_metadata_and_multibyte_bytes_are_measured_without_stripping(self):
        retained=deepcopy(RETAINED);retained['items'][0]['note']='汉'*500
        before=packed(retained);validate_document(retained)
        value=self.build(days=2,retained=retained)
        by_id={item['id']:item for item in value['items']}
        for original in retained['items']:self.assertEqual(by_id[original['id']],original)
        self.assertEqual(len(value['items']),len(retained['items'])+7)
        self.assertEqual(value['sources'],retained['sources'])
        self.assertEqual(value['title'],retained['title'])
        self.assertGreater(len(packed(value)),len(packed(value).decode()))
        self.assertEqual(representation_size(value)[2],len(packed(value)))
        self.assertEqual(packed(retained),before)

    def test_skeleton_that_fits_alone_is_refused_when_the_complete_hotel_graph_exceeds_60(self):
        with self.assertRaises(CapacityExceeded):self.build(days=10)
        retained=deepcopy(RETAINED);before=packed(retained)
        with self.assertRaises(CapacityExceeded):self.build(days=9,retained=retained)
        self.assertEqual(packed(retained),before)

    def test_range_does_not_collapse_to_its_only_recognised_endpoint(self):
        item = fixed()
        fields = {'fixed_items': [item]}
        for description in ('第一天到第十一天住这家酒店', '第1天到第11天住这家酒店', 'day 1 through day 11'):
            item['description'] = description
            self.assertEqual(fixed_day_map(fields, 14, None), {item['item_id']: (1, 11)})
            with self.assertRaises(InvalidInput):
                fixed_day_map(fields, 10, None)
        for description in ('第1天到第0天', '第1天到第百天', '第1天或第十一天', '第1天到第3天后',
                            'day 1 or day 100', 'day 1 through day 0', 'day 1 to day 02'):
            item['description'] = description
            with self.subTest(description=description), self.assertRaises(InvalidInput):
                fixed_day_map(fields, 14, None)

    def test_shared_day_units_keep_both_endpoints_and_choices_stay_unresolved(self):
        item = fixed()
        fields = {'fixed_items': [item]}
        for description, expected in (
            ('第一至第十一天我9:00–10:00要在酒店集合', (1, 11)),
            ('第1至11天住这家酒店', (1, 11)),
            ('第一天到第十一天住这家酒店', (1, 11)),
            ('Hotel stay day 1 through 3', (1, 3)),
            ('Day 1 - 09:00 hotel meetup', (1, 1)),
            ('第十一天在酒店集合', (11, 11)),
        ):
            item['description'] = description
            with self.subTest(description=description):
                self.assertEqual(fixed_day_map(fields, 14, None), {item['item_id']: expected})
        for description in ('第一至第十一天', '第十一天或第十二日', '第十一天或十二天',
                            '第一或第三天', '第十一至第一天', 'day 1 through 30', 'day 1 or 3',
                            '第十一天或第十二', '第1天至11', 'day 1 through 3 or 4', '1 through day 3'):
            item['description'] = description
            count = 10 if description == '第一至第十一天' else 14
            with self.subTest(description=description), self.assertRaises(InvalidInput):
                fixed_day_map(fields, count, None)

    def test_a_single_day_must_not_have_an_unresolved_neighbour(self):
        item = fixed()
        fields = {'fixed_items': [item]}
        for description in (
            '第一～第十一天', '第1~第十一天', '第十一天～次日', '第十一天或次日', '次日或者第十一天',
            '第十一天或另一天', '第一至第十一天或次日', '第十一天或', '前一天至第十一天',
            'day 1 or the 2nd day', 'the 2nd day or day 1', 'day 1 or the following day',
            'day 1 through 3 or the 5th day', 'day 1 until further notice', 'day 1 through',
            'day 1 (or a later date)', 'another date or on the first day', 'day 1 morning or the 2nd day',
            '第十一天早上或次日', '第十一天（或另选一天）', '第一～第十一天或第十二天',
        ):
            item['description'] = description
            with self.subTest(description=description), self.assertRaises(InvalidInput):
                fixed_day_map(fields, 14, None)
        for description in ('Day 1 - 09:00', 'Day 1 – 9 am', '第一天 09:00～10:00 集合',
                            '09:00 - Day 1', 'On the first day, meet at the hotel at 9:00'):
            item['description'] = description
            with self.subTest(description=description):
                self.assertEqual(fixed_day_map(fields, 14, None), {item['item_id']: (1, 1)})

    def test_time_qualifiers_do_not_turn_a_choice_or_relative_day_into_a_single_day(self):
        item = fixed()
        fields = {'fixed_items': [item]}
        for day, periods, alternatives in (
            ('第十一天', ('', '上午', '的上午', '晚上', ' 09:00–10:00 '),
             ('或另一天上午', '或隔天上午', '的前一天', '的后两天', '至隔日', '或其他日期')),
            ('day 11', ('', ' morning', ' in the afternoon', ' at 09:00', ' - 09:00 to 10:00'),
             (' or another date', ' through an unspecified day', ' or tomorrow morning')),
        ):
            for period in periods:
                item['description'] = day + period
                with self.subTest(single=item['description']):
                    self.assertEqual(fixed_day_map(fields, 14, None), {item['item_id']: (11, 11)})
                for alternative in alternatives:
                    item['description'] = day + period + alternative
                    with self.subTest(ambiguous=item['description']), self.assertRaises(InvalidInput):
                        fixed_day_map(fields, 14, None)
        for description in ('the day before day 11', 'two days after day 11', '前一天或上午第十一天',
                            '第十一天上午，另选日期', '第十一天上午（2026-12-01）', 'the week before day 11',
                            'before day 11', '第十一天的前一周'):
            item['description'] = description
            with self.subTest(relative=description), self.assertRaises(InvalidInput):
                fixed_day_map(fields, 14, None)
        for description in ('第一天到达酒店后，我9:00–10:00要在酒店集合', '第一天上午到达酒店后集合',
                            '第一天上午酒店集合。请给每天的行程分时段。', '第一天9:00前往酒店'):
            item['description'] = description
            with self.subTest(arrival=description):
                self.assertEqual(fixed_day_map(fields, 14, None), {item['item_id']: (1, 1)})

    def test_only_a_complete_forward_day_phrase_can_bind_a_fixed_item(self):
        item = fixed()
        fields = {'fixed_items': [item]}
        for day, number in (('第 2 天', 2), ('第二天', 2), ('第十一天', 11), ('第 11 天', 11)):
            for suffix in ('', '上午', '前往酒店', '到达酒店后', ' 09:00–10:00'):
                item['description'] = day + suffix + '，我在酒店集合'
                with self.subTest(valid=item['description']):
                    self.assertEqual(fixed_day_map(fields, 14, None), {item['item_id']: (number, number)})
            for template in ('倒数{}', '倒数 {}', '从最后往前数{}', '大约{}', '预计在{}',
                             '{}前', '{}上午前', '{}以前', '{}左右', '{}前后', '{}附近', '{}加两日'):
                for pause in ('', '，', ',', ' '):
                    item['description'] = template.format(day) + pause + '我在酒店集合'
                    with self.subTest(modified=item['description']), self.assertRaises(InvalidInput):
                        fixed_day_map(fields, 14, None)
        for text in ('day 2 from the end', 'approximately day 2', 'by day 2', 'day 2 or so',
                     'day 2 at the latest', 'after the morning of day 2', 'day 2 plus 24 hours',
                     '倒数第一至第十一天', '第一至第十一天之前', 'around day 1 through day 3'):
            item['description'] = text
            with self.subTest(modified=text), self.assertRaises(InvalidInput):
                fixed_day_map(fields, 14, None)

    def test_fixed_day_mapping_has_no_day_one_date_or_out_of_window_fallback(self):
        item=fixed();self.assertEqual(fixed_day_map({'fixed_items':[item]},3,None),{item['item_id']:(2,2)})
        item['description']='固定集合'
        with self.assertRaises(InvalidInput):fixed_day_map({'fixed_items':[item]},3,None)
        for edge in ('start','end'):item[edge]['date']=dict(state='known',value='2026-12-02')
        item['description']='2026-12-02固定集合'
        self.assertEqual(fixed_day_map({'fixed_items':[item]},3,'2026-12-01'),{item['item_id']:(2,2)})
        with self.assertRaises(InvalidInput):fixed_day_map({'fixed_items':[item]},3,'2026-12-03')


if __name__=='__main__':unittest.main()
