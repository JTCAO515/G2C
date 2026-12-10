"""#2903 (CJ_LIO_MEMORY_MASK, off by default): the three paths that hand earlier originals to a planning or profile model
leave out what P-3 leaves out of the answer context (`lio_memory_mask.read_mask`): erased originals and the origins of
stopped items, whole, with their references.

1. `NationalLioPlanning` (intake and planning context, and the fallback tool path): `_without_erased` also leaves out
   `Mask.masked`, with the same fallback; a stopped origin that is the barrier or date boundary, or holds publication,
   raises `MaskedAnchor` (execute: None, the read-only answer; fallback tool path: no history).
2. `local_lio_planning.planning_texts`: a chain with an erased or stopped original, or an unreadable mask, is None.
3. `ProfileContext.capture`: stopped and erased earlier originals are left out; a stored profile sourced from one is
   dropped whole; an unreadable mask is RuntimeDenied.

Switch off, each path gives exactly what it gave before (fixed expected values below) and never reads the mask.
`read_mask` is replaced by a stub. The PG proofs with a real paused item and a real `cj_memory_history_origin` row are
the 'stopped' scenario of lio_failed_history_pg.py (planning path) and the #2903 case of lio_exploration_profile_pg.py
(profile path).
"""
import json
import os
import unittest
from datetime import date
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import patch

from cj_api.lio_memory_mask import Mask
from cj_api.lio_planning_grounding import PlanningTurn
from cj_api.local_lio_national import CONTEXT, MaskedAnchor, NationalLioPlanning
from cj_api import local_lio_planning
from cj_api.local_lio_planning import ASK_MORE, LioPlanning, planning_texts
from cj_api.local_lio_exploration_profile import ProfileContext
from cj_api.lio_exploration_profile import Original
from cj_memory.runtime import RuntimeDenied

BINDING = type('Binding', (), dict(scope='s', conversation_id='c1', generation='g1', message_sequence=9, run_id='r',
                                   message_id='m9'))()
DAY = date(2026, 12, 1)


def raw(mid, text):
    return json.dumps(dict(version='MESSAGE-send.1', conversation_id='c1', message_id=mid, text=text, trip_id=None,
                           creation_intent='none', expected_generation='g1', expected_sequence=0)).encode()


def digest(mid, text):
    from cj_api.local_lio_national import Command
    return sha256(Command.parse_original(raw(mid, text)).raw).hexdigest()


def national_row(mid, sequence, text):
    return (mid, sequence, raw(mid, text), digest(mid, text), None, 'completed')


def fact(*mids):
    return dict(value=1, sources=[dict(message_id=mid, quote='x') for mid in mids])


def mask(dropped=(), masked=()):
    return Mask(1, frozenset(dropped), frozenset(masked), frozenset(dropped) | frozenset(masked))


def env(switch):
    return patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': switch})


class Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class NationalDatabase:
    """The reads of `_read_context` (sourced=False): the recent rows, the latest planning context, the older rows."""
    def __init__(self, rows, previous=None, older=()):
        self.rows, self.older = rows, list(older)
        self.pending = None if previous is None else (rows[0][0], CONTEXT + json.dumps(previous))

    def connect(self, scope):
        database = self

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                if 'effect_committed' in sql:
                    return Result([] if database.pending is None else [database.pending])
                if 'LIMIT %s' in sql:
                    return Result(database.rows)
                return Result([r for r in database.older if r[0] in params[-1]])
        return Connection()


RECENT = [national_row('m3', 3, '两个人'), national_row('m2', 2, '我喜欢安静的酒店'), national_row('m1', 1, '帮我规划成都三天行程')]


class National(unittest.TestCase):
    def planning(self, rows=RECENT, previous=None, older=()):
        planning = NationalLioPlanning(NationalDatabase(rows, previous, older), None)
        return planning

    def read(self, switch, result, previous=None, rows=RECENT, older=()):
        planning = self.planning(rows, previous, older)
        with env(switch), patch('cj_api.lio_memory_mask.read_mask', return_value=result) as read, \
                patch('cj_message.lio_context_given.note') as note:
            turns, refs, after = planning.context(BINDING, PlanningTurn('现在呢', DAY))
        noted = note.call_args.kwargs['originals']
        return [t.text for t in turns], [r['message_id'] for r in refs], after, read, noted

    def test_switch_off_is_unchanged_and_reads_no_mask(self):
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m2')))
        texts, ids, after, read, noted = self.read('off', mask(masked={'m2'}), previous)
        self.assertEqual(texts, ['帮我规划成都三天行程', '我喜欢安静的酒店', '两个人', '现在呢'])
        self.assertEqual(ids, ['m1', 'm2', 'm3'])
        self.assertEqual(after, previous)
        self.assertEqual(noted, ['m1', 'm2', 'm3'])
        read.assert_not_called()

    def test_switch_off_fallback_tool_path_is_unchanged(self):
        planning = self.planning()
        messages = [dict(role='system', content='S'), dict(role='user', content='现在呢')]
        with env('off'), patch('cj_api.lio_memory_mask.read_mask', return_value=mask(masked={'m1'})) as read:
            given, refs = planning.answer_context(BINDING, messages)
        self.assertEqual(given, [dict(role='system', content='S'), dict(role='user', content='帮我规划成都三天行程'),
                                 dict(role='user', content='我喜欢安静的酒店'), dict(role='user', content='两个人'),
                                 dict(role='user', content='现在呢')])
        self.assertEqual(refs, tuple(dict(conversation_id='c1', generation='g1', message_id=mid, sequence=sequence,
                                          input_sha256=digest(mid, text))
                                     for mid, sequence, text in (('m1', 1, '帮我规划成都三天行程'),
                                                                 ('m2', 2, '我喜欢安静的酒店'), ('m3', 3, '两个人'))))
        read.assert_not_called()

    def test_a_stopped_origin_is_left_out_and_not_noted(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            texts, ids, after, read, noted = self.read('on', mask(masked={'m2'}))
        self.assertEqual(texts, ['帮我规划成都三天行程', '两个人', '现在呢'])
        self.assertEqual(ids, ['m1', 'm3'])
        self.assertEqual(noted, ['m1', 'm3'])
        self.assertIsNone(after)
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PLANNING_MASKED_DROPPED run_id=r dropped=1 masked=1 '
                                       'context_reset=False'])
        (_, _, refs), _ = read.call_args
        self.assertEqual([r['message_id'] for r in refs], ['m3', 'm2', 'm1'])   # the same read, not a second one
        self.assertEqual(read.call_count, 1)

    def test_facts_city_and_grant_from_a_stopped_origin_fall_back(self):
        for previous in (dict(authority='plan', status='plan_preview', facts=dict(city=fact('m2'), days=fact('m3'))),
                         dict(authority='plan', status='needs_details', facts={}, resolved_city_source_message_id='m2'),
                         dict(authority='save', status='needs_details', facts=dict(city=fact('m3')),
                              authority_source_message_ids=['m2'])):
            _, ids, after, _, _ = self.read('on', mask(masked={'m2'}), previous)
            self.assertEqual(after, dict(authority='none', status='consult', facts={}, nonplanning_message_ids=[]),
                             previous)
            self.assertEqual(ids, ['m1', 'm3'])

    def test_the_fallback_drops_what_only_the_old_anchors_pulled_in(self):
        older = [national_row('m0', 0, '成都')]
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m0'), days=fact('m2')))
        texts, ids, after, _, noted = self.read('on', mask(masked={'m2'}), previous, older=older)
        self.assertEqual(ids, ['m1', 'm3'])
        self.assertEqual(noted, ['m1', 'm3'])
        self.assertEqual(after['facts'], {})

    def test_a_context_that_did_not_use_it_is_kept(self):
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m1')))
        _, ids, after, _, _ = self.read('on', mask(masked={'m2'}), previous)
        self.assertEqual(after, previous)
        self.assertEqual(ids, ['m1', 'm3'])

    def test_unreadable_mask_is_unchanged(self):
        texts, ids, after, _, noted = self.read('on', None)
        self.assertEqual(ids, ['m1', 'm2', 'm3'])
        self.assertEqual(noted, ['m1', 'm2', 'm3'])

    def test_a_stopped_barrier_date_boundary_or_hold_declines_planning(self):
        cases = [(dict(authority='none', status='discussion', facts={}, authority_barrier_message_id='m2'), RECENT, 'anchor'),
                 (dict(authority='none', status='discussion', facts={}, date_boundary_message_id='m2'), RECENT, 'anchor'),
                 (None, [RECENT[0], national_row('m2', 2, '先别发布，等我确认'), RECENT[2]], 'held')]
        for previous, rows, reason in cases:
            planning = self.planning(rows, previous)
            with env('on'), patch('cj_api.lio_memory_mask.read_mask', return_value=mask(masked={'m2'})), \
                    patch('cj_message.lio_context_given.note') as note, \
                    self.assertLogs('cj_usage.audit', 'INFO') as logs:
                with self.assertRaises(MaskedAnchor) as raised:
                    planning.context(BINDING, PlanningTurn('现在呢', DAY))
                note.assert_not_called()
            self.assertEqual(raised.exception.reason, reason)
            self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PLANNING_MASKED_DECLINED run_id=r reason=' + reason])

    def test_execute_answers_read_only_and_the_fallback_tool_path_keeps_no_history(self):
        previous = dict(authority='none', status='discussion', facts={}, authority_barrier_message_id='m2')
        planning = self.planning(RECENT, previous)
        worker = SimpleNamespace()
        messages = [dict(role='user', content='现在呢')]
        with env('on'), patch('cj_api.lio_memory_mask.read_mask', return_value=mask(masked={'m2'})), \
                patch('cj_message.lio_context_given.note') as note, \
                self.assertLogs('cj_usage.audit', 'INFO') as logs:
            self.assertIsNone(planning.execute(worker, BINDING, None, '现在呢', SimpleNamespace(locale='zh', question_day=DAY)))
            self.assertEqual(planning.answer_context(BINDING, messages), (messages, ()))
        note.assert_not_called()
        self.assertFalse(hasattr(worker, 'lio_context_city'))
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PLANNING_MASKED_DECLINED run_id=r reason=anchor'] * 2)

    def test_an_erased_barrier_is_kept_for_the_fence_while_a_stopped_origin_goes(self):
        previous = dict(authority='plan', status='needs_details', facts=dict(city=fact('m2')),
                        authority_barrier_message_id='m3')
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            texts, ids, after, _, _ = self.read('on', mask(dropped={'m3'}, masked={'m2'}), previous)
        self.assertEqual(ids, ['m1', 'm3'])
        self.assertEqual(after, dict(authority='none', status='consult', facts={}, authority_barrier_message_id='m3',
                                     nonplanning_message_ids=[]))
        self.assertEqual(logs.output, [
            'INFO:cj_usage.audit:LIO_PLANNING_ERASED_KEPT run_id=r dropped=1 reason=anchor',
            'INFO:cj_usage.audit:LIO_PLANNING_MASKED_DROPPED run_id=r dropped=1 masked=1 context_reset=True'])

    def test_only_erased_keeps_the_old_audit_line(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            _, ids, _, _, _ = self.read('on', mask(dropped={'m2'}))
        self.assertEqual(ids, ['m1', 'm3'])
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PLANNING_ERASED_DROPPED run_id=r dropped=1 context_reset=False'])


def chain_row(mid, sequence, text, marker=ASK_MORE, erased=False):
    body = raw(mid, text)
    return (mid, sequence, None if erased else body, digest(mid, text), DAY, 'completed', marker)


CHAIN = [chain_row('m3', 3, '两个人'), chain_row('m2', 2, '我喜欢安静的酒店'), chain_row('m1', 1, '帮我规划北京三天行程')]


class ChainDatabase:
    def __init__(self, rows):
        self.rows = rows

    def connect(self, scope):
        rows = self.rows

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                return Result(rows)
        return Connection()


class Chain(unittest.TestCase):
    EXPECTED = ((PlanningTurn('帮我规划北京三天行程', DAY), PlanningTurn('我喜欢安静的酒店', DAY),
                 PlanningTurn('两个人', DAY), PlanningTurn('下周去', DAY)),
                tuple(dict(conversation_id='c1', generation='g1', message_id=mid, sequence=sequence,
                           input_sha256=digest(mid, text))
                      for mid, sequence, text in (('m1', 1, '帮我规划北京三天行程'), ('m2', 2, '我喜欢安静的酒店'),
                                                  ('m3', 3, '两个人'))),
                (ASK_MORE, ASK_MORE, ASK_MORE))

    def texts(self, switch, result, rows=CHAIN):
        with env(switch), patch('cj_api.lio_memory_mask.read_mask', return_value=result) as read, \
                patch('cj_message.lio_context_given.note') as note:
            value = planning_texts(ChainDatabase(rows), BINDING, PlanningTurn('下周去', DAY))
        return value, read, note

    def test_switch_off_is_unchanged_and_reads_no_mask(self):
        value, read, note = self.texts('off', mask(masked={'m2'}))
        self.assertEqual(value, self.EXPECTED)
        note.assert_called_once_with('r', originals=['m3', 'm2', 'm1'])
        read.assert_not_called()

    def test_switch_off_an_erased_link_still_fails_as_before(self):
        with self.assertRaises(TypeError):
            self.texts('off', None, [CHAIN[0], chain_row('m2', 2, 'x', erased=True), CHAIN[2]])

    def test_a_clean_chain_is_the_same_with_the_switch_on(self):
        value, read, note = self.texts('on', mask(masked={'m7'}))
        self.assertEqual(value, self.EXPECTED)
        (_, _, refs), _ = read.call_args
        self.assertEqual(tuple(refs), tuple(reversed(self.EXPECTED[1])))
        note.assert_called_once_with('r', originals=['m3', 'm2', 'm1'])

    def test_a_stopped_or_erased_link_or_an_unreadable_mask_gives_no_chain(self):
        for result, reason in ((mask(masked={'m2'}), 'masked'), (mask(dropped={'m1'}), 'masked'), (None, 'unreadable')):
            with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                value, _, note = self.texts('on', result)
            self.assertIsNone(value)
            note.assert_not_called()
            self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PLANNING_CHAIN_DECLINED run_id=r reason=' + reason])

    def test_an_erased_link_gives_no_chain_and_reads_no_mask(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            value, read, note = self.texts('on', mask(), [CHAIN[0], chain_row('m2', 2, 'x', erased=True), CHAIN[2]])
        self.assertIsNone(value)
        read.assert_not_called()
        note.assert_not_called()
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PLANNING_CHAIN_DECLINED run_id=r reason=erased'])

    def test_execute_then_answers_read_only(self):
        planning = LioPlanning(ChainDatabase(CHAIN), None)
        with env('on'), patch('cj_api.lio_memory_mask.read_mask', return_value=mask(masked={'m1'})), \
                patch('cj_message.lio_context_given.note') as note, self.assertLogs('cj_usage.audit', 'INFO'):
            self.assertIsNone(planning.execute(SimpleNamespace(), BINDING, None, '下周去',
                                               SimpleNamespace(locale='zh', question_day=DAY)))
        note.assert_not_called()


PROFILE_BINDING = type('Binding', (), dict(scope='s', conversation_id='c1', generation='g1', message_sequence=12,
                                           run_id='r', message_id='m12'))()


def profile_row(mid, sequence, text, erased=False):
    body = raw(mid, text)
    return (mid, sequence, None if erased else body, sha256(body).hexdigest(), 'r' if mid == 'm12' else 'run-' + mid)


class ProfileDatabase:
    def __init__(self, rows, stored):
        self.rows, self.stored, self.reads = rows, stored, []

    def connect(self, scope):
        database = self

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                database.reads.append(params)
                if 'cj_run_event' in sql:
                    return Result([] if database.stored is None else [('stored',)])
                return Result(database.rows)
        return Connection()


def stored_profile(*mids):
    return SimpleNamespace(factors=[SimpleNamespace(state='known', sources=[SimpleNamespace(kind='message', message_id=mid)])
                                    for mid in mids])


# m2 is outside the recent window (sequence > 12-8) and read only because the stored profile's fact cites it.
PROFILE_ROWS = [profile_row('m2', 2, '成都'), profile_row('m8', 8, '我喜欢安静的酒店'), profile_row('m10', 10, '三天'),
                profile_row('m12', 12, '现在呢')]


class Profile(unittest.TestCase):
    def capture(self, switch, result, rows=PROFILE_ROWS, stored=('m2',)):
        profile = None if stored is None else stored_profile(*stored)
        host = ProfileContext(ProfileDatabase(rows, profile))
        with env(switch), patch('cj_api.lio_memory_mask.read_mask', return_value=result) as read, \
                patch('cj_api.local_lio_exploration_profile.decode_context', return_value=profile), \
                patch('cj_message.lio_context_given.note') as note, \
                patch('cj_message.lio_context_given.note_derived') as derived:
            originals, refs, after = host.capture(PROFILE_BINDING)
        return originals, refs, after, profile, read, note, derived

    def test_switch_off_is_unchanged_and_reads_no_mask(self):
        originals, refs, after, profile, read, note, derived = self.capture('off', mask(masked={'m8', 'm2'}))
        self.assertEqual(originals, (Original('m2', 2, '成都'), Original('m8', 8, '我喜欢安静的酒店'),
                                     Original('m10', 10, '三天'), Original('m12', 12, '现在呢')))
        self.assertEqual(refs, tuple(dict(conversation_id='c1', generation='g1', message_id=row[0], sequence=row[1],
                                          input_sha256=row[3]) for row in PROFILE_ROWS))
        self.assertIs(after, profile)
        note.assert_called_once_with('r', originals=['m2', 'm8', 'm10'])
        derived.assert_called_once_with('r')
        read.assert_not_called()

    def test_switch_off_an_erased_original_still_fails_as_before(self):
        rows = [PROFILE_ROWS[0], profile_row('m8', 8, 'x', erased=True), *PROFILE_ROWS[2:]]
        with self.assertRaises(RuntimeDenied):
            self.capture('off', None, rows)

    def test_a_stopped_origin_is_left_out_and_the_profile_kept(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            originals, refs, after, profile, read, note, derived = self.capture('on', mask(masked={'m8'}))
        self.assertEqual([o.message_id for o in originals], ['m2', 'm10', 'm12'])
        self.assertEqual([r['message_id'] for r in refs], ['m2', 'm10', 'm12'])
        self.assertIs(after, profile)
        note.assert_called_once_with('r', originals=['m2', 'm10'])
        (_, _, given), _ = read.call_args
        self.assertEqual([r['message_id'] for r in given], ['m2', 'm8', 'm10'])   # earlier originals only
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PROFILE_MASKED_DROPPED run_id=r dropped=1 stored_reset=False'])

    def test_a_stored_fact_from_a_stopped_origin_drops_the_stored_profile(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            originals, refs, after, _, _, note, derived = self.capture('on', mask(masked={'m2'}))
        self.assertIsNone(after)
        self.assertEqual([o.message_id for o in originals], ['m8', 'm10', 'm12'])
        self.assertEqual([r['message_id'] for r in refs], ['m8', 'm10', 'm12'])
        note.assert_called_once_with('r', originals=['m8', 'm10'])
        derived.assert_not_called()
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_PROFILE_MASKED_DROPPED run_id=r dropped=1 stored_reset=True'])

    def test_the_stored_profile_reset_drops_originals_only_its_facts_pulled_in(self):
        originals, _, after, _, _, _, _ = self.capture('on', mask(masked={'m8'}), stored=('m2', 'm8'))
        self.assertIsNone(after)
        self.assertEqual([o.message_id for o in originals], ['m10', 'm12'])

    def test_an_erased_earlier_original_is_left_out(self):
        rows = [PROFILE_ROWS[0], profile_row('m8', 8, 'x', erased=True), *PROFILE_ROWS[2:]]
        originals, _, after, profile, read, _, _ = self.capture('on', mask(), rows)
        self.assertEqual([o.message_id for o in originals], ['m2', 'm10', 'm12'])
        self.assertIs(after, profile)
        (_, _, given), _ = read.call_args
        self.assertEqual([r['message_id'] for r in given], ['m2', 'm10'])
        erased_source = [profile_row('m2', 2, 'x', erased=True), *PROFILE_ROWS[1:]]
        originals, _, after, _, _, _, _ = self.capture('on', mask(), erased_source)
        self.assertIsNone(after)
        self.assertEqual([o.message_id for o in originals], ['m8', 'm10', 'm12'])

    def test_an_erased_current_message_still_fails(self):
        rows = [*PROFILE_ROWS[:3], profile_row('m12', 12, 'x', erased=True)]
        with self.assertRaises(RuntimeDenied):
            self.capture('on', mask(), rows)

    def test_an_unreadable_mask_is_denied(self):
        with self.assertRaises(RuntimeDenied):
            self.capture('on', None)

    def test_nothing_left_out_is_the_same_as_off(self):
        on = self.capture('on', mask(masked={'m7'}))
        off = self.capture('off', None)
        self.assertEqual(on[:2], off[:2])
        self.assertIs(on[2], on[3])
        self.assertEqual(on[5].call_args, off[5].call_args)

    def test_no_earlier_original_reads_no_mask(self):
        _, _, _, _, read, _, _ = self.capture('on', None, [PROFILE_ROWS[-1]], stored=None)
        read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
