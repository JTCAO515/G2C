"""LIO-place-check.1 contract: the examples, the offline checker, and the server writer/reader agreeing with both."""
import json
from pathlib import Path
import sys
import unittest

from cj_api import lio_place_check as pc
from cj_api.lio_place_check_route import READ_LIMIT, merge
from cj_message.domain import Unavailable
from cj_message.lio_timeline import PLACE_CHECK_EFFECT

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = ROOT / 'contracts/message'
sys.path.insert(0, str(CONTRACTS))
import check_lio_place_check as contract  # noqa: E402

EXAMPLES = json.loads((CONTRACTS / 'lio-place-check-examples.1.json').read_text(encoding='utf-8'))
AT = '2026-12-02T06:30:05Z'
PALACE = dict(id='B000A8UIN8', name='故宫博物院', location='116.397026,39.918058', address='景山前街4号')


class Examples(unittest.TestCase):
    def test_every_valid_example_passes_and_every_invalid_one_fails(self):
        self.assertEqual(contract.run_examples(), (len(EXAMPLES['valid']), len(EXAMPLES['invalid'])))
        names = ' | '.join(row['name'] for row in EXAMPLES['invalid'])
        for rule in ('without the prefix', 'sorted', 'not compact', 'item_id twice', 'unverified with a provider id',
                     'unconfirmed', 'place instead of place_check', 'without the address key', 'differ from raw',
                     'WGS-84', 'offset', 'rows but no stored version', 'item text', '61 checks'):
            self.assertIn(rule, names)

    def test_the_server_reads_exactly_the_effects_the_contract_accepts(self):
        for example in EXAMPLES['valid'] + EXAMPLES['invalid']:
            if example['kind'] != 'effect':
                continue
            with self.subTest(example['name']):
                accepted = example in EXAMPLES['valid']
                try:
                    pc.read_effect(example['value'])
                except (ValueError, TypeError):
                    self.assertFalse(accepted)
                else:
                    self.assertTrue(accepted)


class Writer(unittest.TestCase):
    def test_the_module_writes_contract_effects(self):
        checks = [dict(item_id='d1-a', place_check=pc.matched(PALACE, AT)),
                  dict(item_id='d1-b', place_check=pc.matched(dict(PALACE, address='  '), AT)),
                  dict(item_id='d2-a', place_check=pc.unverified(AT))]
        value = pc.effect('trip-run-0001', 3, checks)
        self.assertEqual(contract.check_effect(value), pc.read_effect(value))
        self.assertEqual(pc.EFFECT, PLACE_CHECK_EFFECT)
        self.assertEqual(pc.EFFECT, contract.PREFIX)
        response = merge('trip-run-0001', [value])
        self.assertEqual(response, dict(version=pc.VERSION, trip_id='trip-run-0001', trip_version=3,
                                        checks=[dict(item_id=row['item_id'], trip_version=3, place_check=row['place_check'])
                                                for row in checks]))
        contract.check_response(response)
        contract.check_response(merge('trip-run-0001', []))


class Reader(unittest.TestCase):
    def test_the_route_merges_every_stored_effect_newest_run_first(self):
        old = pc.effect('trip-run-0001', 1, [dict(item_id='d1-palace', place_check=pc.unverified(AT)),
                                             dict(item_id='d1-shop', place_check=pc.unverified(AT))])
        new = pc.effect('trip-run-0001', 4, [dict(item_id='d2-museum', place_check=pc.unverified(AT)),
                                             dict(item_id='d1-palace', place_check=pc.matched(PALACE, AT))])
        merged = merge('trip-run-0001', [new, old])                     # the reader's order: newest run first
        contract.check_response(merged)
        self.assertEqual(merged['trip_version'], 4)
        self.assertEqual([(r['item_id'], r['trip_version'], r['place_check']['state']) for r in merged['checks']],
                         [('d2-museum', 4, 'unverified'), ('d1-palace', 4, 'matched'), ('d1-shop', 1, 'unverified')])
        # a row that is not readable, or of another trip, makes the read unavailable rather than partial
        for broken in ([new, 'lio_place_check.1:{}'], [pc.effect('trip-other', 1, [])]):
            with self.assertRaises(Unavailable):
                merge('trip-run-0001', broken)
        self.assertEqual(READ_LIMIT, 20)


if __name__ == '__main__':
    unittest.main()
