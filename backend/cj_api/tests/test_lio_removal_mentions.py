"""#2643: a removal request is another possible source of the deleted preference."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from psycopg import OperationalError
from cj_api import lio_memory_mask as mask
from test_lio_memory_mask_account import A, B, NOW, AccountDb, Message, at, binding, refs, seen
from test_lio_state import raw


def turn(n, text, *, conversation='c1', scope=A, run=None):
    row = Message('m%d' % n, conversation, n, at(n), scope=scope, run=run)
    row.raw = raw(conversation, row.mid, text)
    row.sha = sha256(row.raw).hexdigest()
    return row


class RemovalMentions(unittest.TestCase):
    def test_erased_origin_and_removal_outside_window_still_withhold_direct_and_indirect_quotes(self):
        for source, instruction in (
            ('Please remember that I prefer slow-paced trips.', 'Actually, please delete that slow-pace preference completely.'),
            ('请记住我喜欢慢节奏的旅行。', '请把慢节奏的偏好删掉。'),
            ('I prefer a slow pace.', 'Please forget my slow pace.'),
            ('我喜欢安静的酒店。', '请删掉我喜欢安静酒店的记忆。'),
            ('I prefer quiet hotels.', 'Forget my quiet hotels preference.'),
            ('I enjoy museums.', 'Please forget my museums.'),
            ('请记住我喜欢慢节奏。', '麻烦删掉我的慢节奏。'),
            ('我喜欢慢节奏。', '请取消我的慢节奏偏好。'),
            ('我喜欢慢节奏。', '我的慢节奏偏好请删除。'),
            ('I prefer not too spicy food.', 'Forget my not too spicy food and quiet hotels.'),
            ('I prefer slow-paced trips.', 'Do not delete my quiet hotels, but forget my slow-paced trips.'),
            ('我喜欢慢节奏。', '删除我爱慢节奏旅行的记录。'),
            ('I prefer slow-paced trips.', 'Please clear your memory of my slow-paced trips.'),
            ('I prefer slow-paced trips.', 'Clear out any memory of my slow-paced trips.'),
            ('I prefer slow-paced trips.', 'Forget slow-paced trips and remove the museum from my route.'),
            ('I prefer slow-paced trips.', 'Clear the memories about my quiet hotels and slow-paced trips.'),
            ('I prefer slow-paced trips.', 'Please clear all my slow-pace preferences.'),
            ('I prefer slow-paced trips.', 'Please forget my slow-paced trips and quiet hotels, thanks.'),
            ('我喜欢慢节奏。', '请把慢节奏和安静的酒店删掉，谢谢。'),
            ('I prefer slow-paced trips.', 'Clear both my quiet hotels and my slow-paced trips.'),
            ('I prefer quiet hotels.', 'Please forget my slow-paced trips and quiet hotels, thanks.'),
            ('我喜欢慢节奏。', '请把安静的酒店、博物馆以及慢节奏删掉。'),
            ('I prefer slow-paced trips.', 'Forget quiet hotels, museums, and slow-paced trips.'),
            ('I prefer slow-paced trips.', 'Please delete my slow-pace preference and keep quiet hotels.'),
            ('我喜欢慢节奏。', '别删安静的酒店，但把慢节奏删掉。'),
            ('I prefer slow-paced trips.', 'Please do not use my slow-paced trips.'),
            ('I prefer slow-paced trips.', 'Please forget my slow-paced trips, thanks.'),
            ('I prefer slow-paced trips.', 'Please forget my slow-paced trips thank you!'),
            ('I prefer slow-paced trips.', 'Forget my “slow-paced trips”，please！'),
            ('I prefer quiet hotels.', 'Remove my quiet hotels, thank you so much.'),
            ('I prefer a slow pace.', 'Clear my slow-pace preference, please.'),
            ('请记住我喜欢慢节奏。', '请把慢节奏删掉。'),
            ('我喜欢慢节奏。', '麻烦将我的「慢节奏」删除，谢谢你！'),
            ('我喜欢慢节奏。', '请忘掉我的慢节奏，谢谢。'),
            ('我喜欢慢节奏。', '请把慢节奏删掉吧，多谢！'),
            ('我喜欢慢节奏。', '请删掉我的慢节奏吧，谢谢啦！'),
            ('I prefer slow-paced trips.', 'It is clear outside, forget my slow‑paced trips — thanks!'),
        ):
            with self.subTest(instruction=instruction):
                rows = [turn(1, source), turn(2, instruction), turn(3, 'Where next?', conversation='c2'),
                        turn(4, 'What else?', conversation='c2'), turn(5, 'How much?', conversation='c2')]
                db = AccountDb(rows, fenced=rows[:1], records={
                    (A, 'm2'): [seen()], (A, 'm3'): [seen('m2')],
                    (A, 'm4'): [seen(replies=['m3'])], (A, 'm5'): [seen('m3')]})
                result = mask.read_mask(db, binding(), refs(*rows))
                self.assertEqual((result.dropped, result.masked, result.withheld),
                                 ({'m1'}, {'m2'}, {'m1', 'm2', 'm3', 'm4'}))
                self.assertEqual(mask.read_mask(db, binding(conversation='c2'), refs(*rows[2:])).withheld,
                                 {'m3', 'm4'})

    def test_no_unrelated_message_or_other_account_is_masked(self):
        rows = [turn(1, 'I prefer slow-paced trips.'), turn(2, 'Delete my quiet hotels preference.'),
                turn(3, 'I prefer slow-paced trips. Delete my booking.'), turn(4, 'Remove the museum from tomorrow’s route.'),
                turn(5, 'Please delete that slow-pace preference.'), turn(6, 'Delete my slow-pace preference.', run=NOW)]
        other = [turn(1, 'I prefer slow-paced trips.', scope=B), turn(5, 'Delete my slow-pace preference.', scope=B)]
        db = AccountDb([*rows, *other], origins=[(A, 'pace', rows[:1])], items={(A, 'pace'): 'disabled'},
                       records={(A, row.mid): [seen()] for row in rows})
        prior = refs(*rows[:-1])
        result = mask.read_mask(db, binding(), prior)
        self.assertEqual((result.masked, result.withheld), ({'m1', 'm5'}, {'m1', 'm5'}))
        self.assertEqual(mask.read_mask(db, binding(scope=B), refs(*other)).masked, set())
        db.items[A, 'pace'] = 'active'
        self.assertEqual(mask.read_mask(db, binding(), prior).masked, set())
        for sql, params in db.statements:
            if 'raw_input' in sql:
                self.assertIn('WHERE scope=%s', sql)
                self.assertEqual(params[0], A)
                self.assertNotIn('m6', params[-1])

    def test_ordinary_use_of_clear_keeps_the_original_and_reply(self):
        rows = [turn(1, 'I prefer slow-paced trips.'), turn(2, 'I prefer clear weather.')]
        db = AccountDb(rows, fenced=rows[:1], records={(A, 'm2'): [seen()]})
        result = mask.read_mask(db, binding(), refs(*rows))
        self.assertEqual((result.dropped, result.masked, result.withheld), ({'m1'}, set(), {'m1'}))

    def test_unrelated_weather_and_route_keep_their_direct_and_indirect_replies(self):
        for other in ('My preference is clear weather.', 'Clear skies are my preference.',
                      'Remove the museum from tomorrow’s route, thanks.',
                      'Please forget my quiet hotels, thanks.', '请把安静的酒店删掉，谢谢。',
                      'Please clear your memory of my quiet hotels.',
                      'Please keep slow-paced trips but forget my quiet hotels.',
                      'Please do not remove slow-paced trips and quiet hotels.',
                      'Please remove my quiet hotels and museums.',
                      'Delete my quiet hotels preference but keep slow-paced trips.',
                      'Please do not delete my slow-pace preference.',
                      'Please never clear my memory of slow-paced trips.',
                      '请不要把慢节奏删掉。', '请别删除我的慢节奏偏好。',
                      'My preference is clear weather and quiet hotels.'):
            with self.subTest(other=other):
                rows = [turn(1, 'I prefer slow-paced trips.'), turn(2, other),
                        turn(3, 'What else?'), turn(4, 'And tomorrow?')]
                db = AccountDb(rows, fenced=rows[:1], records={
                    (A, 'm2'): [seen()], (A, 'm3'): [seen('m2')], (A, 'm4'): [seen(replies=['m3'])]})
                result = mask.read_mask(db, binding(), refs(*rows))
                self.assertEqual((result.dropped, result.masked, result.withheld), ({'m1'}, set(), {'m1'}))

    def test_removing_stops_from_a_route_is_not_a_memory_request(self):
        rows = [turn(1, 'I like museums.'), turn(2, 'Remove the museum and the park from my itinerary.')]
        db = AccountDb(rows, fenced=rows[:1], records={(A, 'm2'): [seen()]})
        result = mask.read_mask(db, binding(), refs(*rows))
        self.assertEqual((result.masked, result.withheld), (set(), {'m1'}))

    def test_scan_limit_never_rereads_the_other_conversation(self):
        rows = [turn(1, '我喜欢慢节奏。', conversation='c2'), turn(2, '请删除慢节奏偏好。'), turn(3, 'How much?')]
        for cap in (1, 2):
            db = AccountDb(rows, fenced=rows[:1], records={(A, 'm3'): [seen('m2')]})
            with patch.object(mask, 'MAX_SCAN', cap):
                result = mask.read_mask(db, binding(), refs(*rows[1:]))
            self.assertTrue(result.within_conversation)
            self.assertEqual(result.masked, {'m2'})
            self.assertIn('m3', result.withheld)
            sql, params = next((s, p) for s, p in db.statements if 'raw_input' in s)
            self.assertIn('conversation_id=%s AND generation=%s AND sequence<%s', sql)
            self.assertEqual(params[:3], (A, 'c1', 'g'))
            self.assertNotIn('m1', params[-1])

    def test_corrupt_receipt_or_failed_lookup_cannot_restore_the_secret(self):
        rows = [turn(1, 'I prefer a slow pace.'), turn(2, 'Delete my slow-pace preference.'), turn(3, 'Any tips?')]
        rows[1].sha = '0' * 64
        self.assertEqual(mask.read_mask(AccountDb(rows, fenced=rows[:1]), binding(), refs(*rows)).masked, {'m2'})

        class Unavailable(AccountDb):
            def _rows(self, sql, params):
                if 'raw_input' in sql:
                    raise OperationalError('no access')
                return super()._rows(sql, params)

        db = Unavailable(rows, fenced=rows[:1])
        with self.assertLogs('cj_usage.audit', 'INFO') as audit:
            result = mask.read_mask(db, binding(), refs(*rows))
        self.assertEqual((result.dropped, result.masked), ({'m1'}, {'m2', 'm3'}))
        self.assertNotIn('slow', str(audit.output))
