"""#2717: the planning context leaves out an erased original (CJ_LIO_MEMORY_MASK=on), without relaxing any hold.

`NationalLioPlanning._without_erased` on the rows `_read_context` read; `read_mask` (P-3, #2643) is replaced by a stub that
names the fenced message. The PG proof (same conversation, real fence row, context_invalid off / completed on) is in
lio_failed_history_pg.py, scenario `erased`.
"""
import json
import os
import unittest
from unittest.mock import patch

from cj_api.local_lio_national import NationalLioPlanning
from cj_api.lio_memory_mask import Mask

BINDING = type('Binding', (), dict(scope='s', conversation_id='c1', generation='g1', message_sequence=9, run_id='r'))()


def raw(mid, text):
    return json.dumps(dict(version='MESSAGE-send.1', conversation_id='c1', message_id=mid, text=text, trip_id=None,
                           creation_intent='none', expected_generation='g1', expected_sequence=0)).encode()


def row(mid, sequence, text='去成都玩三天'):
    return (mid, sequence, raw(mid, text), 'a' * 64, None, 'completed')


ROWS = [row('m3', 3), row('m2', 2), row('m1', 1)]   # _read_context order: newest first


def fact(*mids):
    return dict(value=1, sources=[dict(message_id=mid, quote='x') for mid in mids])


class WithoutErased(unittest.TestCase):
    def run_with(self, rows, previous, dropped=('m2',), switch='on', mask=True):
        planning = object.__new__(NationalLioPlanning)
        planning.database = None
        result = None if not mask else Mask(1, frozenset(dropped), frozenset(), frozenset(dropped))
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': switch}), \
                patch('cj_api.lio_memory_mask.read_mask', return_value=result) as read:
            kept, after = planning._without_erased(BINDING, list(rows), previous)
        return kept, after, read

    def ids(self, rows):
        return [r[0] for r in rows]

    def test_switch_off_reads_nothing_and_keeps_everything(self):
        kept, after, read = self.run_with(ROWS, None, switch='off')
        self.assertEqual(self.ids(kept), ['m3', 'm2', 'm1'])
        read.assert_not_called()

    def test_the_fenced_original_is_left_out_with_the_refs_read_mask_was_given(self):
        kept, after, read = self.run_with(ROWS, None)
        self.assertEqual(self.ids(kept), ['m3', 'm1'])
        self.assertIsNone(after)
        (_, binding, refs), _ = read.call_args
        self.assertEqual([r['message_id'] for r in refs], ['m3', 'm2', 'm1'])
        self.assertEqual(set(refs[0]), {'conversation_id', 'generation', 'message_id', 'sequence', 'input_sha256'})

    def test_unreadable_or_nothing_fenced_keeps_everything(self):
        for kwargs in (dict(mask=False), dict(dropped=())):
            kept, _, _ = self.run_with(ROWS, None, **kwargs)
            self.assertEqual(self.ids(kept), ['m3', 'm2', 'm1'])

    def test_a_context_that_leaned_on_it_becomes_the_conservative_one(self):
        previous = dict(authority='plan', status='plan_preview', facts=dict(city=fact('m2'), duration_days=fact('m3')),
                        city=dict(status='resolved'), resolved_city_source_message_id='m3',
                        nonplanning_message_ids=['m2', 'm1'])
        kept, after, _ = self.run_with(ROWS, previous)
        self.assertEqual(self.ids(kept), ['m3', 'm1'])
        self.assertEqual(after, dict(authority='none', status='consult', facts={}, nonplanning_message_ids=['m1']))

    def test_the_known_barrier_and_date_boundary_are_kept_in_the_conservative_one(self):
        previous = dict(authority='none', status='discussion', facts=dict(city=fact('m2')),
                        authority_barrier_message_id='m3', date_boundary_message_id='m1')
        _, after, _ = self.run_with(ROWS, previous)
        self.assertEqual(after, dict(authority='none', status='consult', facts={}, authority_barrier_message_id='m3',
                                     date_boundary_message_id='m1', nonplanning_message_ids=[]))

    def test_a_context_that_did_not_use_it_is_unchanged(self):
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m3')))
        _, after, _ = self.run_with(ROWS, previous)
        self.assertIs(after, previous)

    def test_a_city_resolved_from_it_resets_the_context(self):
        previous = dict(authority='plan', status='needs_details', facts={}, resolved_city_source_message_id='m2')
        _, after, _ = self.run_with(ROWS, previous)
        self.assertEqual(after['facts'], {})
        self.assertNotIn('resolved_city_source_message_id', after)

    def test_a_barrier_or_date_boundary_on_it_keeps_everything(self):
        """Leaving it out would lose the hold: the turn ends as before (refused by the fence), never relaxed."""
        for key in ('authority_barrier_message_id', 'date_boundary_message_id'):
            previous = dict(authority='none', status='discussion', facts={}, **{key: 'm2'})
            kept, after, _ = self.run_with(ROWS, previous)
            self.assertEqual(self.ids(kept), ['m3', 'm2', 'm1'], key)
            self.assertIs(after, previous)

    def test_an_erased_original_that_held_publication_keeps_everything(self):
        rows = [row('m3', 3), row('m2', 2, '先别发布，等我确认'), row('m1', 1)]
        kept, after, _ = self.run_with(rows, None)
        self.assertEqual(self.ids(kept), ['m3', 'm2', 'm1'])

    def test_an_unparsable_erased_original_keeps_everything(self):
        rows = [row('m3', 3), ('m2', 2, b'{', 'a' * 64, None, 'completed'), row('m1', 1)]
        kept, _, _ = self.run_with(rows, None)
        self.assertEqual(self.ids(kept), ['m3', 'm2', 'm1'])


if __name__ == '__main__':
    unittest.main()
