"""#2717: the planning context leaves out an erased original (CJ_LIO_MEMORY_MASK=on), without relaxing any hold.

`NationalLioPlanning._without_erased` on the rows `_read_context` read; `read_mask` (P-3, #2643) is replaced by a stub that
names the fenced message. The PG proof (same conversation, real fence row, context_invalid off / completed on) is in
lio_failed_history_pg.py, scenario `erased`.

#2951: a planning grant records the request messages it leans on (`authority_source_message_ids`) and erasing one revokes
it; the fallback keeps the read-only restriction and drops originals only the old anchors had pulled in. `ReadContext`
runs the real `_read_context` call site on a fake database.
"""
import json
import os
import unittest
from datetime import date
from types import SimpleNamespace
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
    def run_with(self, rows, previous, dropped=('m2',), switch='on', mask=True, window=None):
        planning = object.__new__(NationalLioPlanning)
        planning.database = None
        result = None if not mask else Mask(1, frozenset(dropped), frozenset(), frozenset(dropped))
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': switch}), \
                patch('cj_api.lio_memory_mask.read_mask', return_value=result) as read:
            kept, after = planning._without_erased(BINDING, list(rows), previous, window=window)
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

    def test_a_grant_whose_request_was_erased_is_revoked(self):
        """#2951: the request gave only the grant; the facts came from another message. Erasing the request revokes it."""
        previous = dict(authority='save', status='needs_details', facts=dict(city=fact('m3')),
                        authority_source_message_ids=['m2'])
        _, after, _ = self.run_with(ROWS, previous)
        self.assertEqual(after, dict(authority='none', status='consult', facts={}, nonplanning_message_ids=[]))

    def test_a_grant_whose_requests_are_kept_is_unchanged(self):
        previous = dict(authority='save', status='needs_details', facts=dict(city=fact('m3')),
                        authority_source_message_ids=['m3', 'm1'])
        _, after, _ = self.run_with(ROWS, previous)
        self.assertIs(after, previous)

    def test_a_grant_recorded_before_the_field_is_weighed_as_before(self):
        previous = dict(authority='save', status='needs_details', facts=dict(city=fact('m3')))
        _, after, _ = self.run_with(ROWS, previous)
        self.assertIs(after, previous)

    def test_the_fallback_keeps_the_read_only_restriction_without_the_erased_original(self):
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m2')),
                        read_only_data_message_ids=['m3', 'm2'])
        _, after, _ = self.run_with(ROWS, previous)
        self.assertEqual(after['read_only_data_message_ids'], ['m3'])
        only_erased = dict(previous, read_only_data_message_ids=['m2'])
        _, after, _ = self.run_with(ROWS, only_erased)
        self.assertNotIn('read_only_data_message_ids', after)

    def test_the_fallback_drops_originals_only_the_old_anchors_pulled_in(self):
        rows = [row('m3', 3), row('m2', 2), row('m1', 1), row('m0', 0)]
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m2'), duration_days=fact('m0')),
                        authority_barrier_message_id='m1')
        kept, _, _ = self.run_with(rows, previous, window={'m3', 'm2'})
        self.assertEqual(self.ids(kept), ['m3', 'm1'])    # m0 only backed a dropped fact; the barrier m1 stays
        unchanged = dict(authority='plan', status='needs_details', facts=dict(city=fact('m3'), duration_days=fact('m0')))
        kept, after, _ = self.run_with(rows, unchanged, window={'m3', 'm2'})
        self.assertIs(after, unchanged)
        self.assertEqual(self.ids(kept), ['m3', 'm1', 'm0'])

    def test_an_unparsable_erased_original_keeps_everything(self):
        rows = [row('m3', 3), ('m2', 2, b'{', 'a' * 64, None, 'completed'), row('m1', 1)]
        kept, _, _ = self.run_with(rows, None)
        self.assertEqual(self.ids(kept), ['m3', 'm2', 'm1'])


class GrantRoots(unittest.TestCase):
    def test_a_grant_leans_on_its_request_and_those_before_it(self):
        self.assertEqual(NationalLioPlanning._grant_roots(None, 'm4'), ['m4'])
        self.assertEqual(NationalLioPlanning._grant_roots(dict(authority='none'), None), [])
        carried = dict(authority='plan', authority_source_message_ids=['m2'])
        self.assertEqual(NationalLioPlanning._grant_roots(carried, 'm4'), ['m2', 'm4'])
        self.assertEqual(NationalLioPlanning._grant_roots(carried, 'm2'), ['m2'])
        self.assertIsNone(NationalLioPlanning._grant_roots(dict(authority='plan'), None))   # unknown root
        self.assertEqual(NationalLioPlanning._grant_roots(dict(authority='plan'), 'm4'), ['m4'])   # at least this one

    def test_only_a_grant_with_a_known_root_records_it(self):
        with_grant = NationalLioPlanning._with_grant
        self.assertEqual(with_grant(dict(authority='save', status='x'), ['m2']),
                         dict(authority='save', status='x', authority_source_message_ids=['m2']))
        self.assertEqual(with_grant(dict(authority='none', status='x', authority_source_message_ids=['m2']), ['m2']),
                         dict(authority='none', status='x'))
        self.assertEqual(with_grant(dict(authority='plan', status='x', authority_source_message_ids=['old']), None),
                         dict(authority='plan', status='x'))


class FakeDatabase:
    """The three reads of `_read_context` (sourced=False): the recent rows, the latest planning context, the older rows
    its anchors name."""
    def __init__(self, rows, pending, older):
        self.rows, self.pending, self.older, self.reads = rows, pending, older, []

    def connect(self, scope):
        database = self

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                database.reads.append(sql)
                result = (database.rows if 'LIMIT %s' in sql and 'effect_committed' not in sql else
                          [database.pending] if 'effect_committed' in sql else
                          [r for r in database.older if r[0] in params[-1]])
                return type('Result', (), dict(fetchall=lambda self: result,
                                               fetchone=lambda self: result[0] if result else None))()
        return Connection()


def real_row(mid, sequence, text='去成都玩三天'):
    from hashlib import sha256
    from cj_api.local_lio_national import Command
    body = raw(mid, text)
    return (mid, sequence, body, sha256(Command.parse_original(body).raw).hexdigest(), None, 'completed')


class ReadContext(unittest.TestCase):
    def read(self, previous, dropped):
        from cj_api.local_lio_national import CONTEXT
        from cj_api.lio_planning_grounding import PlanningTurn
        planning = object.__new__(NationalLioPlanning)
        recent = [real_row('m3', 3, '第三句'), real_row('m2', 2, '帮我做行程并保存')]
        planning.database = FakeDatabase(recent, ('m2', CONTEXT + json.dumps(previous)), [real_row('m0', 0, '成都')])
        mask = Mask(1, frozenset(dropped), frozenset(), frozenset(dropped))
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'on'}), \
                patch('cj_api.lio_memory_mask.read_mask', return_value=mask) as read:
            turns, refs, after = planning._read_context(BINDING, PlanningTurn('现在呢', None), sourced=False)
        return turns, refs, after, read

    def test_the_call_site_revokes_the_grant_and_drops_what_only_its_anchors_pulled_in(self):
        previous = dict(authority='save', status='needs_details', facts=dict(city=fact('m0')),
                        authority_source_message_ids=['m2'])
        turns, refs, after, read = self.read(previous, {'m2'})
        (_, _, given), _ = read.call_args
        self.assertEqual([r['message_id'] for r in given], ['m3', 'm2', 'm0'])   # the window and the anchor's row
        self.assertEqual(after, dict(authority='none', status='consult', facts={}, nonplanning_message_ids=[]))
        self.assertEqual([r['message_id'] for r in refs], ['m3'])
        self.assertEqual([t.text for t in turns], ['第三句', '现在呢'])
        self.assertEqual(refs[0]['input_sha256'], real_row('m3', 3, '第三句')[3])   # refs keep their own row's digest

    def test_the_call_site_keeps_a_grant_whose_request_stays(self):
        previous = dict(authority='save', status='needs_details', facts=dict(city=fact('m0')),
                        authority_source_message_ids=['m2'])
        turns, refs, after, _ = self.read(previous, {'m3'})
        self.assertEqual(after['authority'], 'save')
        self.assertEqual([r['message_id'] for r in refs], ['m0', 'm2'])

    def test_the_sourced_call_site_recomputes_uncompleted_and_holds_on_what_is_kept(self):
        """sourced: the failed request m2 (an uncompleted root) is erased; after the reset neither it nor the anchor row m0
        is read, the uncompleted list no longer names it, and the hold in m3 still sets the barrier."""
        from cj_api.local_lio_national import CONTEXT
        from cj_api.lio_planning_grounding import PlanningTurn
        planning = object.__new__(NationalLioPlanning)
        hold, failed, anchor = real_row('m3', 3, '先别发布，等我确认'), real_row('m2', 2, '帮我做行程并保存'), real_row('m0', 0, '成都')
        failed = (*failed[:4], date(2026, 12, 1), 'failed')
        previous = dict(authority='save', status='needs_details', facts=dict(city=fact('m0')),
                        authority_source_message_ids=['m2'])
        planning.database = FakeDatabase([hold, failed], ('m3', CONTEXT + json.dumps(previous)), [anchor])
        stored = {mid: body for mid, _, body, *_ in (hold, failed, anchor)}
        digests = {mid: digest for mid, _, _, digest, *_ in (hold, failed, anchor)}
        read = []

        class Sources:
            def active_source_original(self, binding, mid):
                read.append(mid)
                return SimpleNamespace(stored=SimpleNamespace(raw=stored[mid]),
                                       reference=SimpleNamespace(input_sha256=digests[mid]))
        planning.message_context = Sources()
        mask = Mask(1, frozenset({'m2'}), frozenset(), frozenset({'m2'}))
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'on'}), \
                patch('cj_api.lio_memory_mask.read_mask', return_value=mask):
            turns, refs, after = planning._read_context(BINDING, PlanningTurn('现在呢', None), sourced=True)
        self.assertEqual(read, ['m3'])
        self.assertEqual([r['message_id'] for r in refs], ['m3'])
        self.assertNotIn('uncompleted_request_message_ids', after)
        self.assertEqual((after['authority'], after['status'], after['authority_barrier_message_id']),
                         ('none', 'discussion', 'm3'))

    def test_the_answer_only_read_does_not_weigh_the_fence(self):
        from cj_api.lio_planning_grounding import PlanningTurn
        planning = object.__new__(NationalLioPlanning)
        planning.database = FakeDatabase([real_row('m2', 2)], None, [])
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'on'}), \
                patch('cj_api.lio_memory_mask.read_mask') as read:
            planning._read_context(BINDING, PlanningTurn('现在呢', None), sourced=False, answer_only=True)
        read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
