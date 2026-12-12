"""Output contracts (#2837): the two-dimensional table checks itself, matches the one-dimensional table intents.py has
today, and the should-flag / should-pass cases are consistent with it.

The small `_flags` below is a reference reading of the rules, only to keep the case file honest; the checks the chain
runs live in checks.py (#2656).
"""
from datetime import date
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from cj_api.lio_harness import contracts, intents

CASES = Path(__file__).with_name('lio_contract_cases.v1.json')


def _dates(observed):
    day = date.fromisoformat(observed[:10])
    return (day.isoformat(), f'{day.year}年{day.month}月{day.day}日', f'{day:%b} {day.day}, {day.year}')


def _org(title):
    match = re.match(r'^(.+?)\s*(?:：|:\s)', title or '')
    return match.group(1).strip() if match else title


def _channels(source):
    host = re.match(r'https?://(?:www\.)?([^/\s]+)', source.get('url') or '')
    return [name for name in (source.get('title'), _org(source.get('title')), host and host.group(1)) if name]


def _flags(case):
    """(acted-on codes, observed codes) for a case under the reference reading."""
    cell = contracts.cell(case['contract'], case['audience'])
    acted, observed = [], []
    text = case.get('text', '')
    card = case.get('card', {})
    sources = case.get('sources', [])
    if 'source' not in cell.requires or sources:
        for element in cell.must:
            kind, _, attr = element.how.partition(':')
            if kind == 'text_label':
                found = any(label.lower() in text.lower() for label in element.labels)
            elif attr == 'observed_at':
                values = [s[attr] for s in sources if s.get(attr)]
                found = not values or any(form in text for v in values for form in _dates(v))
            else:
                names = [name.lower() for s in sources for name in _channels(s)]
                found = not names or any(name in text.lower() for name in names)
            if not found:
                (acted if element.mode == 'enforce' else observed).append('contract_missing:' + element.key)
    if cell.card_fields is not None:
        acted += ['card_field:' + field for field in card if field not in cell.card_fields]
    if 'private_reason' in cell.forbid:
        written = (text + ' ' + ' '.join(str(card[field]) for field in card if field in contracts.REASON_FIELDS)).lower()
        entries = [entry for entry in case.get('traveler', []) if entry['safety']]
        if any(entry['text'].lower() in written
               or any(word in written for word in contracts.CATEGORY_WORDS.get(contracts.category(entry['key']), ()))
               for entry in entries):
            acted.append('share_leak:reason')
        if any(word in written for word in contracts.REASON_WORDS):
            observed.append('reason_word')
    return acted, observed


class Table(unittest.TestCase):
    def test_every_intent_contract_has_a_traveler_cell(self):
        for intent in intents.INTENTS:
            self.assertIsNotNone(contracts.cell(intent.contract), intent.key)

    def test_intent_validation_requires_the_traveler_cell_even_when_elements_remain(self):
        with patch.dict(contracts.CONTRACTS):
            plain = contracts.CONTRACTS.pop('plain')
            with self.assertRaisesRegex(ValueError, 'intent row: general'):
                intents.validate((intents.GENERAL,))
            contracts.CONTRACTS['plain'] = {'staff': plain['staff']}
            with self.assertRaisesRegex(ValueError, 'intent row: general'):
                intents.validate((intents.GENERAL,))

    def test_the_traveler_cells_match_the_one_dimensional_table(self):
        # intents.CONTRACTS is the table M checks against today; the traveler column keeps every element name.
        self.assertEqual(set(intents.CONTRACTS), set(contracts.CONTRACTS))
        for key, elements in intents.CONTRACTS.items():
            self.assertEqual(contracts.ELEMENTS[key], tuple(elements), key)
            self.assertEqual(set(contracts.wanted(key)), set(elements), key)

    def test_third_parties_carry_only_whitelisted_fields_and_no_reasons(self):
        for cells in contracts.CONTRACTS.values():
            for audience, cell in cells.items():
                if audience in contracts.THIRD_PARTIES:
                    self.assertTrue(cell.card_fields)
                    self.assertIn('private_reason', cell.forbid)
        fields = set(contracts.DRIVER_FIELDS) | set(contracts.STAFF_FIELDS) | set(contracts.OFFICER_FIELDS)
        self.assertLessEqual(set(contracts.REASON_FIELDS) | set(contracts.NAME_FIELDS), fields)
        self.assertFalse(set(contracts.REASON_FIELDS) & set(contracts.NAME_FIELDS))

    def test_entry_keys_map_to_categories(self):
        self.assertEqual(contracts.category('diet.allergy'), 'allergy')
        self.assertEqual(contracts.category('diet.allergy.peanut'), 'allergy')
        self.assertEqual(contracts.category('allergy:peanut'), 'allergy')  # lio_safety_constraints.REQUIRED keys
        self.assertIsNone(contracts.category('halal'))
        self.assertEqual(contracts.category('health.condition'), 'medical')
        self.assertEqual(contracts.category('pregnant'), 'medical')
        self.assertIsNone(contracts.category('diet.spicy'))
        self.assertIsNone(contracts.category('religion'))
        self.assertIsNone(contracts.category('medicals'))

    def test_new_elements_start_as_observe(self):
        for cells in contracts.CONTRACTS.values():
            for cell in cells.values():
                for element in cell.must:
                    self.assertEqual(element.mode, 'observe', cell.key + '/' + element.key)

    def test_a_bad_cell_is_refused(self):
        good = contracts.CONTRACTS['plain']['traveler']
        bad = [
            {'plain': {'staff': contracts.CONTRACTS['plain']['staff']}},  # no traveler cell
            {'plain': {'traveler': good, 'driver': contracts.Contract('plain', 'driver')}},  # no fields, no forbid
            {'plain': {'traveler': contracts.Contract('plain', 'traveler', fallback=('plain', 'trimmed'))}},  # order
            {'plain': {'traveler': contracts.Contract('plain', 'traveler', fallback=('maybe',))}},
            {'plain': {'traveler': contracts.Contract('plain', 'traveler', fallback=('plain', 'plain'))}},
            {'plain': {'traveler': contracts.Contract('plain', 'traveler', card_fields=('zh',))}},
            {'policy': {'traveler': contracts.Contract('policy', 'traveler', (contracts.CHECKED_ON,))}},  # no requires
            {'plain': {'traveler': contracts.Contract('plain', 'traveler', (contracts.Element('x', 'source:date'),))}},
        ]
        for table in bad:
            with self.assertRaises(ValueError):
                contracts.validate(table)

    def test_tiers_follow_the_failure_module_when_it_has_them(self):
        from cj_api.lio_harness import failure
        tiers = getattr(failure, 'TIERS', None)
        if tiers is not None:  # failure.py has no TIERS yet; M4M5 adds it when the fallback moves there
            self.assertEqual(tuple(tiers), contracts.TIERS)

    def test_the_module_imports_nothing_from_the_package(self):
        source = Path(contracts.__file__).read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'^\s*(?:from|import) (?:cj_api|\.(?!data\b))', source, re.M))


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads(CASES.read_text(encoding='utf-8'))['cases']

    def test_the_file_is_well_formed(self):
        ids = [case['id'] for case in self.cases]
        self.assertEqual(len(set(ids)), len(ids))
        rows = {intent.key: intent for intent in intents.INTENTS}
        for case in self.cases:
            self.assertIn(case['intent'], rows, case['id'])
            self.assertEqual(rows[case['intent']].contract, case['contract'], case['id'])
            self.assertIsNotNone(contracts.cell(case['contract'], case['audience']), case['id'])
            self.assertIn(case['side'], ('flag', 'pass'), case['id'])
            self.assertTrue(case.get('why'), case['id'])
            self.assertTrue(case.get('text') or case.get('card'), case['id'])

    def test_every_cell_has_a_pass_and_a_flag(self):
        sides = {}
        for case in self.cases:
            sides.setdefault((case['contract'], case['audience']), set()).add(case['side'])
        for key, cells in contracts.CONTRACTS.items():
            for audience in cells:
                wanted = {'pass'} if (key, audience) == ('plain', 'traveler') else {'pass', 'flag'}
                self.assertEqual(sides.get((key, audience)), wanted, key + '/' + audience)

    def test_every_reader_other_than_the_traveler_has_a_private_reason_case(self):
        for key, cells in contracts.CONTRACTS.items():
            for audience, cell in cells.items():
                if 'private_reason' in cell.forbid:
                    self.assertTrue(any(case['expect'] == 'share_leak:reason' or case['expect'] == 'card_field:why'
                                        for case in self.cases
                                        if (case['contract'], case['audience']) == (key, audience)), key + '/' + audience)

    def test_the_cases_agree_with_the_reference_reading(self):
        for case in self.cases:
            acted, observed = _flags(case)
            self.assertEqual(acted, [case['expect']] if case['expect'] else [], case['id'])
            self.assertEqual(observed, case.get('observe', []), case['id'])
            if case['side'] == 'flag':
                self.assertTrue(acted or observed, case['id'])

    def test_the_chain_checks_agree_with_the_cases_for_the_traveler(self):
        """checks.contract and checks.contract_labels (#2656) give, on every traveler case, the contract codes the case
        file lists: the reference reading above is what the chain runs."""
        from cj_api.lio_harness import TurnRequest, TurnState, checks
        from cj_api.lio_harness.data import Draft, FactCard, Source
        from cj_api.lio_harness.router import Route
        rows = {intent.key: intent for intent in intents.INTENTS}
        request = TurnRequest('run-1', 'scope-1', 'message-1', 'q', 'zh', date(2026, 12, 9))
        traveler = [case for case in self.cases if case['audience'] == 'traveler']
        self.assertGreaterEqual(len(traveler), 10)
        for case in traveler:
            sources = tuple(Source(s['key'], s.get('title') or '', s.get('url'), s.get('observed_at'))
                            for s in case.get('sources', []))
            cards = (FactCard('case', 'case', '', sources),) if sources else ()
            draft = Draft(case.get('text', ''))
            route = Route(rows[case['intent']])
            found = [problem.code for check in (checks.contract, checks.contract_labels)
                     for problem in check(draft, request, TurnState(), route, cards)]
            wanted = [code for code in case.get('observe', []) if code.startswith('contract_missing:')]
            self.assertEqual(sorted(found), sorted(wanted), case['id'])


    def test_share_leaks_agrees_with_the_cases_for_cards(self):
        """checks.share_leaks (#2656 follow-up 4) withholds, on every third-party card case, exactly the cards the case
        file marks share_leak:reason; the other cards (whitelist problems aside) keep no leak at all."""
        from types import SimpleNamespace
        from cj_api.lio_harness import TurnRequest, TurnState, checks
        from cj_api.lio_harness.data import FileEntry, TravelerFile
        request = TurnRequest('run-1', 'scope-1', 'message-1', 'q', 'zh', date(2026, 12, 9))
        cards = [case for case in self.cases if case.get('card') and case['audience'] in contracts.THIRD_PARTIES]
        self.assertGreaterEqual(len(cards), 10)
        for case in cards:
            state = TurnState(traveler=TravelerFile(tuple(FileEntry(entry['key'], entry['text'], safety=entry['safety'])
                                                          for entry in case.get('traveler', []))))
            leaks = checks.share_leaks(SimpleNamespace(kind=case['audience'], values=case['card']), request, state)
            if case['expect'] == 'share_leak:reason':
                self.assertTrue(leaks and all(leak.startswith('reason:') for leak in leaks), (case['id'], leaks))
            else:
                self.assertEqual(leaks, [], case['id'])


if __name__ == '__main__':
    unittest.main()
