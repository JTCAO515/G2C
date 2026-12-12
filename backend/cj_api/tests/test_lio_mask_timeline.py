"""#3022. One account read per timeline, independent per-conversation fallback."""
from dataclasses import replace
import os
import unittest
from unittest.mock import patch

from psycopg import OperationalError

from cj_api import lio_memory_mask as mask, lio_harness_host as host
from cj_api.lio_harness.history import Turn
from cj_api.lio_state import WithinConversation
from test_lio_memory_mask_account import A, B, AccountDb, Message, at, binding, given, seen
from test_lio_removal_mentions import turn


def timeline(*rows):
    return tuple(Turn(r.conversation, r.generation, r.sequence, r.mid, r.run, r.sha, r.taken, 'original',
                      'completed', 'reply') for r in rows)


def load(db, owner, turns, current, locale):
    with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'on'}):
        token = host._LOADING.set((current, locale))
        try:
            return host.memory_masker(db, owner, turns)
        finally:
            host._LOADING.reset(token)


class Timeline(unittest.TestCase):
    def test_1001_account_erased_original_outside_window_never_released_by_empty_memory_list(self):
        source = Message('origin', 'c2', 1, at(0))
        quote, indirect, safe = [Message(mid, 'c1', i, at(i)) for i, mid in enumerate(('q', 'i', 's'), 1)]
        filler = [Message(f'x{i}', 'c3', i, at(i)) for i in range(1, 998)]
        rows = [source, quote, indirect, safe, *filler]
        records = {(A, 'q'): [given(), seen('origin')], (A, 'i'): [given(), seen(replies=['q'])],
                   (A, 's'): [given(), seen('q')]}
        for count in (1000, 1001):
            db = AccountDb(rows[:count], fenced=[source], records=records)
            with patch.object(mask, 'ref_digest', wraps=mask.ref_digest) as digest:
                kept = load(db, A, timeline(quote, indirect, safe, filler[0]), binding(), 'en')
                if count == 1000:
                    self.assertEqual(digest.call_count, 1000 + 4)
            self.assertEqual(isinstance(kept, WithinConversation), count > 1000)
            self.assertEqual([t.reply for t in kept[:3]], [None, None, 'reply'])
            # The single-chat callers (planning and history) must enforce the same boundary.
            direct = mask.read_mask(db, binding(), [x.ref() for x in (quote, indirect, safe)])
            self.assertEqual(direct.withheld, {'q', 'i'})

    def test_one_read_keeps_order_and_protects_stopped_source_removal_and_quotes(self):
        rows = [turn(1, '我喜欢慢节奏。'), turn(2, '请删除慢节奏偏好。', conversation='c2'),
                turn(3, '去哪？', conversation='c3'), turn(4, '票价？')]
        db = AccountDb(rows, items={(A, 'pace'): 'disabled'}, origins=[(A, 'pace', rows[:1])],
                       records={(A, 'm3'): [seen('m2')], (A, 'm4'): [seen()]})
        with patch.object(mask, 'read_mask', wraps=mask.read_mask) as read:
            kept = load(db, A, timeline(*rows), binding(), 'zh')
            self.assertEqual(read.call_count, 1)
        self.assertEqual([(t.message_id, t.text, t.reply) for t in kept], [
            ('m1', mask.PLACEHOLDER['zh'], None), ('m2', mask.PLACEHOLDER['zh'], None),
            ('m3', 'original', None), ('m4', 'original', 'reply')])
        self.assertEqual([s for s, _ in db.statements if s in (mask._RECEIPTS, mask._RECORDS)],
                         [mask._RECEIPTS, mask._RECORDS])

    def test_limits_group_by_generation_and_never_trust_a_cross_chat_quote(self):
        source = Message('b1', 'c1', 1, at(0), generation='older')
        quote = Message('a1', 'c1', 1, at(1))
        indirect = Message('a2', 'c1', 2, at(2))
        safe = Message('a3', 'c1', 3, at(3))
        rows = [source, quote, indirect, safe]
        # A valid empty Memory list cannot certify that the reply never saw the erased original.
        for size in (1000, 1001):
            extra = [Message(f'x{i}', 'c1', i, at(i)) for i in range(4, size + 1)]
            db = AccountDb([*rows, *extra], fenced=[source], records={
                (A, 'a1'): [given(), seen('b1')], (A, 'a2'): [given(), seen(replies=['a1'])],
                (A, 'a3'): [given(), seen()]})
            current = binding()
            current.message_sequence = size + 1
            with self.assertLogs('cj_usage.audit', 'INFO') as audit:
                kept = load(db, A, timeline(*rows), current, 'en')
            self.assertIsInstance(kept, WithinConversation)
            self.assertEqual([(t.message_id, t.reply) for t in kept],
                             [('a1', None), ('a2', None), ('a3', 'reply')])
            self.assertIn('UNVERIFIED_CONTEXT', str(audit.output))
            self.assertEqual([p for s, p in db.statements if s.startswith('SELECT message_id,sequence,')],
                             [(A, 'c1', 'older', 2), (A, 'c1', 'g', size + 1)])
            self.assertEqual(sum(s == mask._RECEIPTS for s, _ in db.statements), 1)
            self.assertFalse(any(s == mask._RECORDS for s, _ in db.statements))

    def test_mixed_effects_cannot_rehabilitate_a_cross_chat_record_after_withdrawal(self):
        other = Message('origin', 'c2', 1, at(0))
        quote, safe = Message('quote', 'c1', 1, at(1)), Message('safe', 'c1', 2, at(2))
        rows = [other, quote, safe] + [Message(f'x{i}', 'c3', i, at(i)) for i in range(1, 999)]
        items = {(A, 'pace'): 'active', (A, 'hotel'): 'active'}
        for effects in ([given('hotel'), seen(), seen('origin')], [seen(replies=['origin']), given(), seen()]):
            db = AccountDb(rows, items=items, origins=[(A, 'pace', [other])],
                           records={(A, 'quote'): effects, (A, 'safe'): [given('hotel'), seen()]})
            window = timeline(quote, safe)
            self.assertEqual(load(db, A, window, binding(), 'en'), window)
            db.items[A, 'pace'] = 'withdrawn'
            db.epoch += 1
            kept = load(db, A, window, binding(), 'en')
            self.assertEqual(kept, (replace(window[0], reply=None), window[1]))

    def test_wrong_owner_mismatched_receipt_and_db_failure_never_return_a_partial_result(self):
        rows = [turn(1, 'First'), turn(2, 'Second', conversation='c2')]
        db = AccountDb(rows)
        with self.assertRaises(ValueError):
            load(db, B, timeline(*rows), binding(), 'en')
        self.assertEqual(db.statements, [])
        self.assertEqual(load(db, A, (), binding(), 'en'), ())
        one, two = timeline(*rows)
        self.assertIsNone(load(db, A, (one, replace(two, sequence=3)), binding(), 'en'))

        class Broken(AccountDb):
            def _rows(self, sql, params):
                if sql.startswith('SELECT message_id,sequence,') and params[1] == 'c2':
                    raise OperationalError('unavailable')
                return super()._rows(sql, params)

        extra = [Message(f'x{i}', 'c3', i, at(i)) for i in range(1, 1001)]
        self.assertIsNone(load(Broken(rows + extra), A, (one, two), binding(), 'en'))

    def test_epoch_change_between_groups_rejects_all_and_no_decision_survives(self):
        rows = [turn(1, 'First'), turn(2, 'Second', conversation='c2')]
        extra = [Message(f'x{i}', 'c3', i, at(i)) for i in range(1, 1001)]

        class Changed(AccountDb):
            def _rows(self, sql, params):
                if sql.startswith('SELECT message_id,sequence,') and params[1] == 'c2' and self.epoch == 3:
                    self.items[A, 'pace'] = 'disabled'
                    self.epoch += 1
                return super()._rows(sql, params)

        db = Changed(rows + extra, origins=[(A, 'pace', rows[:1])], items={(A, 'pace'): 'active'})
        self.assertIsNone(load(db, A, timeline(*rows), binding(), 'en'))
        kept = load(db, A, timeline(*rows), binding(), 'en')
        self.assertEqual((kept[0].text, kept[0].reply), (mask.PLACEHOLDER['en'], None))
