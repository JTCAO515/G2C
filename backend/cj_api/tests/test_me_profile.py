"""ME-PROFILE.1 (build 101, #1883): the strict body, the age rule, per-need consent and the off-by-default switch."""
import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from cj_api import me_profile as profile

NOW = datetime(2026, 12, 16, 8, tzinfo=timezone.utc)
V = 'me-needs-consent.1'


def body(**fields):
    return json.dumps(dict(version='ME-PROFILE.1', **fields)).encode()


def parse(raw):
    return profile.parse_request(raw, now=NOW, minimum=18)


class Request(unittest.TestCase):
    def test_only_the_named_keys_are_changes(self):
        self.assertEqual(parse(body(preferred_name='  Anna  ')), ({'preferred_name': 'Anna'}, None))
        self.assertEqual(parse(body(birth_year_month=None)), ({'birth_year_month': None}, None))
        self.assertEqual(parse(body(needs=['other', 'halal'], consent_text_version=V)), ({'needs': ['halal', 'other']}, V))
        self.assertEqual(parse(body(help_with=[])), ({'help_with': []}, None))

    def test_everything_else_is_refused(self):
        for raw in (b'', b'null', b'[]', b'{}', b'not json', b'\xff', body(), body(consent_text_version=V),
                    body(preferred_name='a', scope='local:someone'), body(preferred_name='a', account='x'),
                    body(preferred_name='a').replace(b'ME-PROFILE.1', b'ME-PROFILE.2'),
                    b'{"version":"ME-PROFILE.1","preferred_name":"a","preferred_name":"b"}',
                    body(preferred_name=''), body(preferred_name='   '), body(preferred_name='x' * 31),
                    body(preferred_name='a\nb'), body(preferred_name='a\x00'), body(preferred_name='a b'),
                    body(preferred_name=7), b'{"version":"ME-PROFILE.1","preferred_name":"\\ud800"}',
                    body(birth_year_month='1994'), body(birth_year_month='1994-13'), body(birth_year_month='1994-07-02'),
                    body(birth_year_month='1899-12'), body(birth_year_month='2027-01'), body(birth_year_month=199407),
                    body(help_with=['plan_trip', 'plan_trip']), body(help_with=['cook']), body(help_with='food'),
                    body(help_with=None), body(needs=['diabetes'], consent_text_version=V), body(needs=[{'code': 'halal'}]),
                    body(needs=['halal'], consent_text_version=''), body(needs=['halal'], consent_text_version='a b'),
                    body(needs=['halal'], consent_text_version=None), body(needs_other='x' * 61), body(needs_other='')):
            with self.subTest(raw=raw[:80]), self.assertRaises(profile.Invalid):
                parse(raw)

    def test_the_age_rule_counts_months_and_the_birthday_month_is_not_reached(self):
        self.assertEqual(parse(body(birth_year_month='2008-11'))[0], {'birth_year_month': '2008-11'})
        for born in ('2008-12', '2009-01', '2026-12'):
            with self.subTest(born=born), self.assertRaises(profile.UnderMinAge):
                parse(body(birth_year_month=born))
        profile.parse_request(body(birth_year_month='2010-11'), now=NOW, minimum=16)

    def test_the_longest_texts_are_accepted(self):
        self.assertEqual(parse(body(preferred_name='名' * 30))[0]['preferred_name'], '名' * 30)
        self.assertEqual(parse(body(needs_other='x' * 60))[0]['needs_other'], 'x' * 60)


class Merge(unittest.TestCase):
    old = dict(profile._EMPTY, needs={'halal': dict(consented_at='t0', consent_text_version=V),
                                      'other': dict(consented_at='t0', consent_text_version=V)}, needs_other='no stairs')

    def test_a_new_need_without_the_consent_text_version_is_refused(self):
        with self.assertRaises(profile.ConsentRequired):
            profile.merge(profile._EMPTY, {'needs': ['halal']}, None, 't1')

    def test_a_kept_need_keeps_its_own_consent_and_a_new_one_is_stamped(self):
        new = profile.merge(self.old, {'needs': ['halal', 'allergy', 'other']}, 'v2', 't1')
        self.assertEqual(new['needs'], {'halal': dict(consented_at='t0', consent_text_version=V),
                                        'allergy': dict(consented_at='t1', consent_text_version='v2'),
                                        'other': dict(consented_at='t0', consent_text_version=V)})

    def test_removing_needs_no_consent_and_takes_the_consent_record_with_it(self):
        new = profile.merge(self.old, {'needs': ['halal']}, None, 't1')
        self.assertEqual(new['needs'], {'halal': dict(consented_at='t0', consent_text_version=V)})
        self.assertIsNone(new['needs_other'])
        self.assertEqual(profile.merge(self.old, {'needs': []}, None, 't1')['needs'], {})

    def test_new_words_under_other_are_a_new_consent(self):
        with self.assertRaises(profile.ConsentRequired):
            profile.merge(self.old, {'needs_other': 'ground floor'}, None, 't1')
        new = profile.merge(self.old, {'needs_other': 'ground floor'}, 'v2', 't1')
        self.assertEqual(new['needs']['other'], dict(consented_at='t1', consent_text_version='v2'))
        self.assertEqual(new['needs']['halal']['consented_at'], 't0')

    def test_clearing_the_words_needs_no_consent(self):
        new = profile.merge(self.old, {'needs_other': None}, None, 't1')
        self.assertIsNone(new['needs_other'])
        self.assertEqual(new['needs'], self.old['needs'])

    def test_words_without_the_other_tick_are_refused(self):
        with self.assertRaises(profile.Invalid):
            profile.merge(profile._EMPTY, {'needs_other': 'x'}, V, 't1')
        with self.assertRaises(profile.Invalid):
            profile.merge(self.old, {'needs': ['halal'], 'needs_other': 'x'}, V, 't1')

    def test_other_fields_leave_needs_alone(self):
        new = profile.merge(self.old, {'preferred_name': 'Anna'}, None, 't1')
        self.assertEqual((new['needs'], new['needs_other'], new['preferred_name']),
                         (self.old['needs'], 'no stairs', 'Anna'))


class Switch(unittest.TestCase):
    def test_off_unless_exactly_on_and_off_registers_nothing(self):
        for value in (None, 'off', '', '1', 'ON', 'true'):
            env = {} if value is None else {profile.SWITCH: value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                self.assertFalse(profile.profile_enabled())
                profile.register_me_profile_routes(None, None, None)    # touches no app: nothing is registered
        with patch.dict(os.environ, {profile.SWITCH: 'on'}, clear=True):
            self.assertTrue(profile.profile_enabled())

    def test_the_minimum_age_is_configurable_and_falls_back_to_the_policy(self):
        for value, expected in ((None, 18), ('16', 16), ('21', 21), ('12', 18), ('0', 18), ('abc', 18), ('999', 18)):
            env = {} if value is None else {profile.MIN_AGE_KEY: value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                self.assertEqual(profile.min_age(), expected)


class Separate(unittest.TestCase):
    def test_no_other_module_reads_this_table(self):
        root = Path(__file__).resolve().parents[1]
        readers = sorted(str(p.relative_to(root)) for p in root.rglob('*.py')
                         if 'tests' not in p.parts and p.name != 'me_profile.py' and 'cj_traveler_profile' in p.read_text())
        self.assertEqual(readers, [])


class Contract(unittest.TestCase):
    def test_the_examples_match_the_schema_and_the_servers_own_parser(self):
        import jsonschema
        root = Path(__file__).resolve().parents[3] / 'contracts/me'
        schema = json.loads((root / 'me-profile-schema.1.json').read_text())
        examples = json.loads((root / 'me-profile-examples.1.json').read_text())
        for kind in ('request', 'response'):
            definition = dict(schema, **{'$ref': '#/$defs/' + kind})
            validator = jsonschema.Draft202012Validator(definition, format_checker=jsonschema.FormatChecker())
            for value in examples['valid_' + kind]:
                validator.validate(value)
                if kind == 'request':
                    parse(json.dumps(value).encode())
            for value in examples['invalid_' + kind]:
                self.assertFalse(validator.is_valid(value), value)
                if kind == 'request':
                    with self.assertRaises(profile.Invalid):
                        parse(json.dumps(value).encode())


if __name__ == '__main__':
    unittest.main()
