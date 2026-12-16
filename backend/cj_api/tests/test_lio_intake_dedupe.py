"""#3317: CJ_LIO_INTAKE_DEDUPE. Off (the default) a repeated name in unknown_fields refuses the intake as it always did
(test_lio_intake_path_overlap, test_lio_intake_reject_detail); on, the repeat is dropped and everything else is checked
as usual."""
import os
import unittest
from unittest.mock import patch

from cj_api.lio_flat_intake import DEDUPE_SWITCH, _observations, dedupe_enabled
from cj_needs.domain import InvalidInput
from deploy.hk.configuration import LIO_SWITCHES

CORE = {'start_date': None, 'party_size': None}


def observe(unknown, uncertain=None, *, values=CORE, scope='core', switch='1'):
    with patch.dict(os.environ, {DEDUPE_SWITCH: switch}):
        return _observations(dict(values), list(unknown), dict(uncertain or {}), scope)


class Dedupe(unittest.TestCase):
    def test_only_the_value_1_turns_it_on(self):
        for value in (None, '', '0', 'on', 'true', ' 1', '1 '):
            with patch.dict(os.environ, {} if value is None else {DEDUPE_SWITCH: value}):
                if value is None:
                    os.environ.pop(DEDUPE_SWITCH, None)
                self.assertFalse(dedupe_enabled(), value)
                with self.assertRaises(InvalidInput):
                    _observations(dict(CORE), ['start_date', 'start_date'], {})

    def test_a_repeated_name_is_read_once(self):
        once = observe(['start_date', 'party_size'], switch='0')
        for unknown in (['start_date', 'start_date', 'party_size'], ['start_date', 'party_size', 'party_size', 'start_date']):
            with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                self.assertEqual(observe(unknown), once)
            self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_INTAKE_PATH_DUPLICATE scope=core count=%d'
                                           % (len(unknown) - 2)])

    def test_a_repeat_that_is_also_uncertain_is_taken_as_uncertain(self):
        self.assertEqual(observe(['start_date', 'start_date'], {'start_date': 'sometime in spring'}),
                         observe(['start_date'], {'start_date': 'sometime in spring'}, switch='0'))

    def test_what_is_wrong_besides_the_repeat_is_still_refused(self):
        for unknown, uncertain, values in (
                (['start_date', 'start_date', 'city'], {}, CORE),
                (['start_date', 'start_date'], {'budget': 'x'}, CORE),
                (['start_date', 'start_date'], {}, {'start_date': '2027-04-01', 'party_size': None}),
                (['party_size', 'party_size'], {'party_size': '  '}, CORE)):
            with self.assertRaises(InvalidInput):
                observe(unknown, uncertain, values=values)

    def test_extra_fields_and_fixed_items_are_not_touched(self):
        for scope in ('extra', 'fixed'):
            with self.assertRaises(InvalidInput):
                observe(['pace', 'pace'], values={'pace': None}, scope=scope)

    def test_the_switch_is_registered_for_hong_kong(self):
        self.assertIn(DEDUPE_SWITCH, LIO_SWITCHES)


if __name__ == '__main__':
    unittest.main()
