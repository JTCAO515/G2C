"""#2643: a booking target cannot override the origin or reply evidence."""
from unittest import TestCase
from unittest.mock import patch

from cj_api import lio_memory_mask as mask
from test_lio_memory_mask_account import A, AccountDb, binding, given, refs, seen
from test_lio_removal_mentions import turn


class BookingMask(TestCase):
    def test_booking_only_and_memory_removal_are_distinct(self):
        for text, keep in (
            ('Please remove my reservation at the quiet hotel.', True),
            ('Remove the booking at a boutique hotel.', True),
            ('Please cancel my reservation at the quiet hotel.', True),
            ('请取消我在安静的酒店的预订。', True),
            ('帮我取消在安静酒店的预定。', True),
            ('I booked a room at a quiet hotel.', True),
            ('我在安静的酒店订了房。', True),
            ('Please remove my quiet hotel preference.', False),
            ('请删除我喜欢安静酒店的记忆。', False),
            ('Please remove my reservation at the quiet hotel and forget my quiet hotels.', False),
            ('请取消我在安静的酒店的预订，并删除安静酒店偏好。', False),
            ('Forget my reservation at the quiet hotel.', False),
        ):
            rows = [turn(1, 'I prefer quiet hotels.'), turn(2, text), turn(3, 'Next?'), turn(4, 'What else?')]
            for timeline in (False, True):
                with self.subTest(text=text, timeline=timeline):
                    db = AccountDb(rows, fenced=rows[:1], records={
                        (A, 'm2'): [seen()], (A, 'm3'): [seen('m2')], (A, 'm4'): [seen(replies=['m3'])]})
                    result = mask.read_mask(db, binding(), refs(*rows), timeline=timeline)
                    self.assertEqual(result.dropped, {'m1'})
                    self.assertEqual(result.masked, set() if keep else {'m2'})
                    self.assertEqual(result.withheld, {'m1'} if keep else {'m1', 'm2', 'm3', 'm4'})

    def test_booking_does_not_exempt_a_source_or_a_reply_that_saw_withdrawn_data(self):
        hotel = turn(1, 'I prefer quiet hotels.')
        booking = turn(2, '请取消我在安静的酒店的预订。')
        rows = [hotel, booking, turn(3, 'Next?'), turn(4, 'When?')]
        records = {(A, 'm2'): [given(), seen('m1')], (A, 'm3'): [seen(replies=['m2'])],
                   (A, 'm4'): [seen(replies=['m3'])]}
        for status in ('disabled', 'withdrawn'):
            for source in (booking, hotel):
                db = AccountDb(rows, items={(A, 'x'): status}, origins=[(A, 'x', [source])], records=records)
                result = mask.read_mask(db, binding(), refs(*rows), timeline=True)
                self.assertEqual(result.masked, {source.mid})
                self.assertTrue({'m2', 'm3', 'm4'} <= result.withheld)
        db = AccountDb(rows, fenced=[hotel, booking], records=records)
        self.assertEqual(mask.read_mask(db, binding(), refs(*rows)).dropped, {'m1', 'm2'})

    def test_booking_reply_carrying_a_deleted_item_and_its_quotes_stay_hidden(self):
        rows = [turn(1, 'I prefer quiet hotels.'), turn(2, 'Remove my booking at the quiet hotel.'),
                turn(3, 'Next?'), turn(4, 'When?')]
        db = AccountDb(rows, fenced=rows[:1], records={
            (A, 'm2'): [given('erased'), seen(memory=True)],
            (A, 'm3'): [seen(replies=['m2'])], (A, 'm4'): [seen(replies=['m3'])]})
        result = mask.read_mask(db, binding(), refs(*rows), timeline=True)
        self.assertEqual((result.dropped, result.masked, result.withheld),
                         ({'m1'}, set(), {'m1', 'm2', 'm3', 'm4'}))

    def test_an_unknown_source_does_not_make_a_booking_exception(self):
        rows = [turn(1, 'Unclassified'), turn(2, 'Remove my booking at the quiet hotel.')]
        db = AccountDb(rows, fenced=rows[:1])
        self.assertEqual(mask.read_mask(db, binding(), refs(*rows)).masked, {'m2'})

    def test_bare_deleted_value_or_mixed_source_cannot_pass_as_an_independent_booking(self):
        for source, booking in (
            ('quiet hotel', 'Please remove my reservation at the quiet hotel.'),
            ('Please remember: quiet hotel.', 'Remove my booking at the quiet hotel.'),
            ('安静的酒店', '请取消我在安静的酒店的预订。'),
            ('记住安静的酒店。', '请取消我在安静的酒店的预订。'),
            ('I prefer quiet hotels. I enjoy museums.', 'Remove my booking at the quiet hotel.'),
        ):
            rows = [turn(1, source), turn(2, booking), turn(3, 'Where?'), turn(4, 'Next?')]
            for order in (rows, rows[::-1]):
                with self.subTest(source=source, first=order[0].mid):
                    db = AccountDb(order, fenced=rows[:1], records={
                        (A, 'm2'): [seen()], (A, 'm3'): [seen('m2')], (A, 'm4'): [seen(replies=['m3'])]})
                    result = mask.read_mask(db, binding(), refs(*rows), timeline=True)
                    self.assertEqual(result.masked, {'m2'})
                    self.assertEqual(result.withheld, {'m1', 'm2', 'm3', 'm4'})

    def test_every_source_must_be_clear_even_when_one_has_a_valid_statement(self):
        rows = [turn(1, 'I prefer quiet hotels.'), turn(2, '安静的酒店', conversation='c2'),
                turn(3, '请取消我在安静的酒店的预订。')]
        db = AccountDb(rows, fenced=rows[:2], records={(A, 'm3'): [seen()]})
        self.assertEqual(mask.read_mask(db, binding(), refs(*rows), timeline=True).masked, {'m3'})

    def test_unmatched_fence_overflow_and_legacy_cutoff_stay_conservative(self):
        rows = [turn(1, 'Please remove my reservation at the quiet hotel.'),
                turn(2, 'Next?'), turn(3, 'I prefer quiet hotels.')]
        db = AccountDb(rows, fenced=[rows[-1]], records={(A, 'm2'): [given()]})
        self.assertIn('m2', mask.read_mask(db, binding(), refs(*rows)).withheld)
        with patch.object(mask, 'MAX_SCAN', 2):
            self.assertIn('m1', mask.read_mask(db, binding(), refs(*rows), timeline=True).masked)
        db = AccountDb(rows, fenced=[rows[-1], turn(4, 'Unknown', conversation='c2')])
        self.assertIn('m1', mask.read_mask(db, binding(), refs(*rows)).masked)
