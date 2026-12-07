"""#2517: a path the intake model put in both unknown_fields and uncertain_fields is taken as uncertain instead of refusing
the whole intake (S17 12-08 23:04Z: LIO_INTAKE_REJECTED code=unknown_paths detail=core:overlap, a plan with no trip).
One audit line names only the schema paths and their count; every other unknown_paths refusal stays."""
import json
import unittest

from cj_api.lio_flat_intake import _observations, parse_flat
from cj_api.lio_national_intake import diagnostic_code
from cj_needs.domain import InvalidInput
import test_lio_intake_start_schema as previous
from lio_flat_fixture import flat_fixture

CORE = {'start_date': None, 'party_size': None}
NOTE = '还没想好哪天，护照号 E1234567'


class Observations(unittest.TestCase):
    def test_a_path_in_both_lists_is_uncertain_and_logged_by_name_only(self):
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            result = _observations(CORE, ['start_date'], {'start_date': NOTE})
        self.assertEqual(result, {'start_date': {'state': 'uncertain', 'note': NOTE}, 'party_size': {'state': 'missing'}})
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_INTAKE_PATH_OVERLAP scope=core fields=start_date count=1'])
        self.assertNotIn('E1234567', ''.join(logs.output))

    def test_both_core_paths_and_other_scopes(self):
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            result = _observations(CORE, ['party_size', 'start_date'], {'start_date': 'a', 'party_size': 'b'})
        self.assertEqual(result, {'start_date': {'state': 'uncertain', 'note': 'a'}, 'party_size': {'state': 'uncertain', 'note': 'b'}})
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_INTAKE_PATH_OVERLAP scope=core fields=party_size|start_date count=2'])
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            result = _observations({'arrival.date': None, 'pace': None}, ['arrival.date', 'pace'], {'arrival.date': 'x'}, 'extra')
        self.assertEqual(result, {'arrival.date': {'state': 'uncertain', 'note': 'x'}, 'pace': {'state': 'unknown'}})
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_INTAKE_PATH_OVERLAP scope=extra fields=arrival.date count=1'])

    def test_a_path_on_one_side_only_is_unchanged_and_not_logged(self):
        with self.assertNoLogs('cj_usage.audit', level='INFO'):
            self.assertEqual(_observations(CORE, ['start_date'], {}),
                             {'start_date': {'state': 'unknown'}, 'party_size': {'state': 'missing'}})
            self.assertEqual(_observations(CORE, [], {'party_size': 'n'}),
                             {'start_date': {'state': 'missing'}, 'party_size': {'state': 'uncertain', 'note': 'n'}})
            self.assertEqual(_observations(dict(CORE, party_size=2), ['start_date'], {}),
                             {'start_date': {'state': 'unknown'}, 'party_size': {'state': 'known', 'value': 2}})

    def test_every_other_unknown_paths_refusal_stays(self):
        for unknown, uncertain, detail in (
            (['start_date', 'start_date'], {}, 'core:duplicate=start_date'),
            (['start_date', 'start_date'], {'start_date': 'x'}, 'core:duplicate=start_date:overlap=start_date'),
            (['护照号码 E1234567'], {}, 'core:not_allowed=1'),
            ([], {'护照号码 E1234567': 'x'}, 'core:not_allowed=1'),
            (['start_date', '护照号码'], {'护照号码': 'x'}, 'core:not_allowed=1:overlap=other'),
        ):
            with self.subTest(detail=detail), self.assertNoLogs('cj_usage.audit', level='INFO'), \
                    self.assertRaises(InvalidInput) as caught:
                _observations(CORE, unknown, uncertain)
            self.assertEqual(diagnostic_code(caught.exception), 'unknown_paths')
            self.assertEqual(caught.exception.detail, detail)

    def test_the_uncertain_side_must_still_hold_a_note_and_no_known_value(self):
        for note in ('', '  '):
            with self.subTest(note=note), self.assertRaises(InvalidInput):
                _observations(CORE, ['start_date'], {'start_date': note})
        with self.assertRaises(InvalidInput):
            _observations(dict(CORE, start_date='2026-12-20'), ['start_date'], {'start_date': 'x'})


class ParseFlat(unittest.TestCase):
    def test_a_whole_intake_with_an_overlapping_start_date_is_accepted_as_uncertain(self):
        value, turns = previous.sample('zh', False)
        value = flat_fixture(value)
        value.update(start_date=None, unknown_fields=['start_date'], uncertain_fields={'start_date': '还未确定'})
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            intake = parse_flat(json.dumps(value), turns)
        self.assertEqual(intake.start_date, {'state': 'uncertain', 'note': '还未确定'})
        self.assertIn('INFO:cj_usage.audit:LIO_INTAKE_PATH_OVERLAP scope=core fields=start_date count=1', logs.output)

    def test_a_fixed_item_with_an_overlapping_path_is_accepted_as_uncertain(self):
        value, turns = previous.sample('zh', True)
        value = flat_fixture(value)
        item = value['fixed_items'][0]
        item.update(start_time=None, unknown_fields=['start_time'], uncertain_fields={'start_time': '时间未定'})
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            parse_flat(json.dumps(value), turns)
        self.assertIn('INFO:cj_usage.audit:LIO_INTAKE_PATH_OVERLAP scope=fixed fields=start_time count=1', logs.output)
        item.update(unknown_fields=['start_time', 'start_time'])
        with self.assertRaises(InvalidInput) as caught:
            parse_flat(json.dumps(value), turns)
        self.assertEqual(caught.exception.detail, 'fixed:duplicate=start_time:overlap=start_time')


if __name__ == '__main__':
    unittest.main()
