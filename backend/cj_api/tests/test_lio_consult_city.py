"""#2437: a consult that names a city has it resolved before the detailed answer, also when the intake needs no tools."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.provider import ProviderFailed
from cj_api.lio_city import CityReference
from cj_api.lio_weather import CITY_EFFECT
from cj_api.real_services import canonical_tool
from cj_fact.visitor import decode_query,lookup
import test_lio_national_execution as execution
from test_lio_planning_flow import answer,context,flow,run

BEIJING=CityReference('110000','北京市','北京市',None,'province','Asia/Shanghai')
RESOLVED=dict(status='resolved',candidates=[BEIJING.__dict__],requested_name='北京',source={})
QUESTIONS=(('北京八达岭长城要预约吗？我是外国人，能用护照吗？','北京','zh'),
           ('Do I need to book the Badaling Great Wall in Beijing? Can I use my passport?','Beijing','en'))
CATALOGUE=Path(__file__).resolve().parents[3]/'knowledge'/'visitor'/'entries'


def consult(text,city):
    wire=flow(text,city=city,days=None,intent='consult',questions=(),reply='Side reply.')
    wire.update(planning_request_index=None,needs_tools=False)
    return wire


@patch.dict('os.environ',{'CJ_LIO_CONSULT_CITY':'1'})
class ConsultNamesCity(unittest.TestCase):
    def test_named_city_is_resolved_before_the_detailed_answer(self):
        for text,city,locale in QUESTIONS:
            with self.subTest(locale=locale):
                with patch('cj_api.local_lio_national.CityReference',side_effect=lambda **k:CityReference(**k)) as built:
                    published,events,lookups,result=run(consult(text,city),text,resolution=RESOLVED,locale=locale)
                self.assertIsNone(result)
                self.assertEqual(published,[])
                self.assertEqual(answer(events),'')
                self.assertEqual([a[2]['query']for a in lookups],[city])
                built.assert_called_once_with(**BEIJING.__dict__)
                committed=[v for k,v in events if k=='effect_committed']
                self.assertTrue(any(v.startswith('lio_city_resolution.1:') for v in committed))
                self.assertTrue(any(v.startswith(CITY_EFFECT) for v in committed))
                stored=context(events)
                self.assertEqual((stored['authority'],stored['status']),('none','consult'))

    def test_the_resolved_city_reaches_the_city_level_visitor_entry(self):
        # What lio_city carries into RealTools.answer: FACT-query.2 with the city, which matches the Badaling entry.
        _,raw=canonical_tool('visitor_fact',json.dumps(dict(topic='passport_booking')),city=BEIJING)
        entry=next(e for path in CATALOGUE.glob('*.json') for e in json.loads(path.read_text(encoding='utf-8'))
                   if e['id']=='visitor.beijing.badaling-passport')
        checked=datetime.fromisoformat(entry['checked_on']).replace(hour=12,tzinfo=timezone.utc)
        found=lookup(CATALOGUE,decode_query(raw),evaluated_at=checked,request_ref='t')
        self.assertIn('visitor.beijing.badaling-passport',[entry['id'] for entry in json.loads(found)['entries']])
        _,national=canonical_tool('visitor_fact',json.dumps(dict(topic='passport_booking')),city=None)
        self.assertEqual(json.loads(national),dict(version='FACT-query.3',topic='passport_booking'))

    def test_without_a_city_nothing_is_resolved(self):
        for text,_,locale in QUESTIONS:
            with self.subTest(locale=locale):
                published,events,lookups,result=run(consult(text,None),text,locale=locale)
                self.assertIsNone(result)
                self.assertEqual((published,lookups,answer(events)),([],[],''))

    def test_ambiguous_or_unknown_city_is_answered_without_a_city_question(self):
        for status,candidates in (('ambiguous',[BEIJING.__dict__,dict(BEIJING.__dict__,adcode='110100')]),
                                  ('not_found',[]),('confirmation_required',[BEIJING.__dict__])):
            for text,city,locale in QUESTIONS:
                with self.subTest(status=status,locale=locale):
                    resolution=dict(status=status,candidates=candidates,requested_name=city,source={})
                    with patch('cj_api.local_lio_national.CityReference') as built:
                        published,events,lookups,result=run(consult(text,city),text,resolution=resolution,locale=locale)
                    self.assertIsNone(result)
                    self.assertEqual((published,answer(events)),([],''))
                    self.assertEqual(len(lookups),1)
                    built.assert_not_called()
                    self.assertFalse([v for k,v in events if k=='effect_committed' and not v.startswith('lio_planning_context.1:')])
                    stored=context(events)
                    self.assertEqual((stored['authority'],stored['status']),('none','consult'))

    def test_a_refused_lookup_is_answered_and_the_run_continues(self):
        original=SimpleNamespace
        def refusing(**kwargs):
            if 'resolve_city' in kwargs:
                def refuse(*a):raise ProviderFailed('AMap guard refused before any request')
                kwargs['resolve_city']=refuse
            return original(**kwargs)
        for text,city,locale in QUESTIONS:
            with self.subTest(locale=locale):
                with patch.object(execution,'SimpleNamespace',side_effect=refusing):
                    published,events,lookups,result=run(consult(text,city),text,locale=locale)
                self.assertIsNone(result)
                self.assertEqual((published,answer(events)),([],''))
                self.assertEqual(context(events)['status'],'consult')

    def test_tool_consult_still_asks_for_an_unresolved_city(self):
        # Unchanged: a consult the intake marks as needing tools keeps its city question.
        text,city,locale=QUESTIONS[0]
        wire=consult(text,city);wire['needs_tools']=True
        resolution=dict(status='not_found',candidates=[],requested_name=city,source={})
        _,events,_,result=run(wire,text,resolution=resolution,locale=locale)
        self.assertIsNotNone(result)
        self.assertIn('还没能确认这个城市',answer(events))


class SwitchOff(unittest.TestCase):
    def test_off_keeps_the_answer_without_a_city_lookup(self):
        for value in (None,'0'):
            env={key:v for key,v in os.environ.items() if key!='CJ_LIO_CONSULT_CITY'}
            if value is not None:env['CJ_LIO_CONSULT_CITY']=value
            for text,city,locale in QUESTIONS:
                with self.subTest(value=value,locale=locale),patch.dict('os.environ',env,clear=True):
                    published,events,lookups,result=run(consult(text,city),text,resolution=RESOLVED,locale=locale)
                    self.assertIsNone(result)
                    self.assertEqual((published,lookups,answer(events)),([],[],''))

    def test_only_zero_or_one(self):
        text,city,locale=QUESTIONS[0]
        with patch.dict('os.environ',{'CJ_LIO_CONSULT_CITY':'yes'}):
            with self.assertRaises(ValueError):run(consult(text,city),text,resolution=RESOLVED,locale=locale)
            # Not read where it cannot apply: no city named.
            self.assertIsNone(run(consult(text,None),text,locale=locale)[3])

    def test_registered_for_the_worker(self):
        path=Path(__file__).resolve().parents[3]/'deploy'/'hk'/'configuration.py'
        if not path.exists():self.skipTest('deploy tree not present')
        self.assertIn("'CJ_LIO_CONSULT_CITY'",path.read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main()
