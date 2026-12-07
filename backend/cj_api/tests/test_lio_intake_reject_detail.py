"""#2315: rejected intakes say which structural check failed, never the model's or traveler's text."""
from datetime import date
import json
from pathlib import Path
from typing import get_args
import unittest

from cj_agent.lio_intake_facts_schema import FieldSource
from cj_agent.lio_intake_optional_schema import OptionalIntake
from cj_api.lio_flat_intake import _observations
from cj_api.lio_flow_intake import parse_flow
from cj_api.lio_national_intake import diagnostic_code,source_binding_detail,source_field_label,SOURCE_FIELD_NAMES
from cj_api.lio_planning_grounding import PlanningTurn
from cj_needs.domain import InvalidInput

DAY=date(2026,12,3)
TURNS=(PlanningTurn('我想去上海玩三天',DAY),PlanningTurn('下周一出发，两个人',DAY))
CASE=json.loads((Path(__file__).parent/'fixtures/lio982-source-rejection.json').read_bytes())


class UnknownPathsDetail(unittest.TestCase):
    def rejected(self,unknown,uncertain,scope='core'):
        with self.assertRaises(InvalidInput) as caught:
            _observations({'start_date':None,'party_size':None},unknown,uncertain,scope)
        self.assertEqual(diagnostic_code(caught.exception),'unknown_paths')
        return caught.exception.detail

    def test_each_failure_kind_names_only_schema_paths(self):
        self.assertEqual(self.rejected(['start_date','start_date'],{}),'core:duplicate=start_date')
        # #2517: an overlap alone is taken as uncertain; with another failure it is still named.
        self.assertEqual(self.rejected(['party_size','party_size'],{'party_size':'不确定'}),'core:duplicate=party_size:overlap=party_size')
        self.assertEqual(self.rejected(['护照号码 E1234567'],{},'fixed'),'fixed:not_allowed=1')

    def test_invented_paths_are_counted_not_named(self):
        detail=self.rejected(['我住在静安寺附近','我住在静安寺附近'],{'我住在静安寺附近':'x'},'extra')
        self.assertEqual(detail,'extra:duplicate=other:not_allowed=1:overlap=other')
        self.assertNotIn('静安寺',detail)

    def test_valid_paths_still_pass(self):
        self.assertEqual(_observations({'start_date':None,'party_size':2},['start_date'],{}),
                         {'start_date':{'state':'unknown'},'party_size':{'state':'known','value':2}})


class SourceBindingDetail(unittest.TestCase):
    def test_off_by_one_index_is_visible_as_elsewhere(self):
        self.assertEqual(source_binding_detail('field.party_size',0,'两个人',TURNS),
                         'field.party_size:quote_not_in_turn:turns=2:elsewhere=1:folded=1')

    def test_out_of_range_empty_and_folded_quotes(self):
        self.assertEqual(source_binding_detail('city',2,'上海',TURNS),'city:index_out_of_range:turns=2:elsewhere=1:folded=1')
        self.assertEqual(source_binding_detail('city',True,'上海',TURNS),'city:index_out_of_range:turns=2:elsewhere=1:folded=1')
        self.assertEqual(source_binding_detail('fixed',0,'',TURNS),'fixed:quote_empty:turns=2:elsewhere=0:folded=0')
        self.assertEqual(source_binding_detail('field.start_date',1,'下周一 出发',TURNS),
                         'field.start_date:quote_not_in_turn:turns=2:elsewhere=0:folded=1')
        self.assertEqual(source_binding_detail('field.other',1,'北京',TURNS),
                         'field.other:quote_not_in_turn:turns=2:elsewhere=0:folded=0')

    def test_field_labels_follow_the_schema_and_hide_invented_keys(self):
        self.assertEqual(SOURCE_FIELD_NAMES-{'fixed_items'},frozenset(get_args(FieldSource.model_fields['field'].annotation)))
        self.assertEqual(source_field_label('arrival.date'),'arrival.date')
        self.assertEqual(source_field_label('fixed_items.3'),'fixed_items.n')
        for name in ('我住在静安寺','budget','fixed_items.x',None,'fixed_items.1\n'):
            self.assertEqual(source_field_label(name),'other')

    def test_original_rejection_carries_detail_without_text(self):
        refs=({'message_id':'fixture-city-original'},)
        turns=tuple(PlanningTurn(text,day)for text,day in zip(CASE['turns'],(date(2026,11,12),date(2026,11,14))))
        with self.assertRaises(InvalidInput) as caught:
            parse_flow(CASE['original_output_utf8'],turns,refs,'fixture-date-followup',None,schema=OptionalIntake)
        detail=caught.exception.detail
        self.assertEqual(diagnostic_code(caught.exception),'field_source_binding')
        self.assertRegex(detail,r'^[a-z_.]+:(index_out_of_range|quote_empty|quote_not_in_turn):turns=\d+:elsewhere=[01]:folded=[01]$')
        output=json.loads(CASE['original_output_utf8'])
        for text in (*CASE['turns'],output['city']['quote']):
            for piece in (text[i:i+3] for i in range(0,max(len(text)-2,1))):
                if piece.strip() and not piece.isascii():self.assertNotIn(piece,detail)


if __name__=='__main__':
    unittest.main()
