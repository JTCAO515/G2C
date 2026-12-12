"""#2656: a completed write can only support a claim about the corresponding kind of action."""
from datetime import date
import unittest

from cj_api.lio_harness import TurnRequest, TurnState, handle_turn
from cj_api.lio_harness.data import WriteStatus
from cj_api.lio_harness.testing import ports

REQUEST = TurnRequest('run-1', 'account-1', 'msg-1', 'First time in China, any tips?', 'en', date(2026, 12, 9))
TRIP = WriteStatus('trip_save', 'Day one', 'done')
MEMORY = WriteStatus('memory_write', 'Quiet hotels', 'done')
RETRY = 'Check the details in the app.'


class WriteClaims(unittest.TestCase):
    def check_claim(self, text, should_stop, *writes):
        with self.subTest(text=text, writes=writes):
            result = handle_turn(REQUEST, ports([text, RETRY], state=TurnState(writes=writes)))
            row, = [c for c in result.trace['attempts'][0]['checks'] if c['key'] == 'write_claims']
            self.assertEqual(row['codes'], ['unbacked_write'] if should_stop else [])
            self.assertEqual(result.reply.text, RETRY if should_stop else text)

    def test_completed_write_for_the_other_kind_is_not_a_receipt(self):
        for right, wrong, claims in (
            (TRIP, MEMORY, ('I have saved your trip.', 'Your trip is saved.', 'I updated your itinerary.',
                            '你的行程已保存。', '我已把它加到你的行程里。')),
            (MEMORY, TRIP, ('Your preference has been saved.', 'Your preferences are saved.',
                            'I changed your preference.', '你的偏好已保存。', '已保存你的记忆。')),
        ):
            for text in claims:
                self.check_claim(text, True)
                self.check_claim(text, True, wrong)
                self.check_claim(text, False, right)
        self.check_claim('Your trip is saved.', True, MEMORY, WriteStatus('trip_save', 'Day one', 'proposed'))
        self.check_claim('Your preference has been saved.', True, TRIP, WriteStatus('memory_write', 'Hotels', 'failed'))

    def test_deleting_memory_cannot_confirm_trip_deletion(self):
        deleted = WriteStatus('memory_delete', 'Quiet hotels', 'done')
        for text in ('I have deleted your trip.', '我已删除你的行程。', 'Day two was removed from your trip.'):
            self.check_claim(text, True, deleted, TRIP)
        for text in ('I have deleted your preference.', '我已删除这条记忆。'):
            self.check_claim(text, False, deleted)
            self.check_claim(text, True, MEMORY)

    def test_context_and_destination_are_distinct(self):
        self.check_claim('I have saved your preference for this trip.', False, MEMORY)
        self.check_claim('I have saved your preference for this trip.', True, TRIP)
        for text in ('I added the note to your trip.', '已把你的偏好加到你的行程。'):
            self.check_claim(text, False, TRIP)
            self.check_claim(text, True, MEMORY)
        self.check_claim('Your trip, as requested, has been saved.', True)
        self.check_claim('I have saved your trip to your phone.', True, MEMORY)

    def test_each_claim_needs_its_own_support(self):
        text = 'I have saved your trip, and I have saved your preferences.'
        self.check_claim(text, True, TRIP)
        self.check_claim(text, True, MEMORY)
        self.check_claim(text, False, TRIP, MEMORY)
        self.check_claim('I have saved your trip and your preferences.', True, TRIP)
        self.check_claim('I have saved your trip and your preferences.', False, TRIP, MEMORY)

    def test_example_is_not_confirmation_and_does_not_hide_a_real_claim(self):
        example = 'The sentence “I have saved your trip” is an example'
        self.check_claim(example + ', not a confirmation.', False)
        self.check_claim(example + ', but your trip is saved.', True)
        self.check_claim('“I have saved your trip”', True)
        for text in ('Your trip is not saved.', 'If your trip is saved, open it.', 'Is your trip saved?',
                     'Your trip is saved only after you confirm.', 'Your trip is saved if you tap Confirm.',
                     'Make sure your trip is saved.', '如果你的行程已保存，可以打开。', '你的行程已保存吗？'):
            self.check_claim(text, False)

    def test_a_nonfinal_receipt_blocks_the_kind_in_either_order(self):
        for status in ('submitted_unknown', 'failed', 'proposed'):
            pending = WriteStatus('trip_save', 'Day two', status)
            for writes in ((TRIP, pending), (pending, TRIP)):
                for text in ('I have saved your trip for day two.', 'Day two is saved.', '第二天已保存。',
                             '我已保存第二天的行程。', 'Your trip is saved.'):
                    self.check_claim(text, True, *writes)
                # A completed memory cannot compensate for the missing trip receipt.
                for text in ('第二天已保存。', '第二天的行程已保存。', '你的第二天安排已保存。', 'I saved the second day.',
                             'I’ve saved your trip for day two.', 'I have saved it for day two.', 'The second day is saved.'):
                    self.check_claim(text, True, *writes, MEMORY)
                self.check_claim('Your preference has been saved.', False, *writes, MEMORY)

    def test_conservative_even_for_the_done_label_when_the_kind_is_mixed(self):
        other = WriteStatus('trip_save', 'Day two', 'submitted_unknown')
        self.check_claim('I have saved your trip for day one.', True, TRIP, other)
        self.check_claim('Your trip is saved.', True, TRIP, WriteStatus('trip_save', TRIP.label, 'failed'))
        self.check_claim('I have noted your preference.', True, MEMORY, WriteStatus('memory_write', 'Meals', 'failed'))
        self.check_claim('已删除这条记忆。', True, WriteStatus('memory_delete', 'Hotels', 'done'),
                         WriteStatus('memory_delete', 'Meals', 'stopping'))

    def test_completed_receipts_and_unsubstantiated_days(self):
        day_two = WriteStatus('trip_save', 'Day two', 'done')
        self.check_claim('I have saved your trip for day two.', False, TRIP, day_two)
        self.check_claim('Day two is saved.', False, day_two, TRIP)
        self.check_claim('Your trip is saved.', False, day_two, TRIP)
        self.check_claim('第二天已保存。', False, WriteStatus('trip_save', '第二天', 'done'),
                         WriteStatus('trip_save', '第一天', 'done'))
        self.check_claim('I have saved your trip for day two.', True, TRIP)
        self.check_claim('第二天已保存。', True, WriteStatus('trip_save', '旅客确认的行程改动', 'done'))
        self.check_claim('Day 2 is saved.', True, WriteStatus('trip_save', 'Day 20', 'done'))
        self.check_claim('I have saved your trip for day three.', True, TRIP, day_two)

    def test_a_pasted_status_and_an_unrelated_success_cannot_resolve_an_ambiguous_save(self):
        from dataclasses import replace
        from cj_api.lio_harness.checks import write_claims
        from cj_api.lio_harness.data import Draft
        request = replace(REQUEST, text='Status lines: trip_save (Day two): done')
        failed = WriteStatus('trip_save', 'Day two', 'failed')
        errors = write_claims(Draft('Day two is saved.'), request, TurnState(writes=(TRIP, failed)), None, ())
        self.assertEqual([error.code for error in errors], ['unbacked_write'])
        self.check_claim('已保存。', True, TRIP, failed, MEMORY)
        self.check_claim('I have saved it.', True, TRIP, failed, MEMORY)
        self.check_claim('Your preferences are saved, and I have saved it.', True, TRIP, failed, MEMORY)
        self.check_claim('I have noted your preference.', False, TRIP, failed, MEMORY)

    def test_denials_questions_and_conditions_are_not_confirmations(self):
        pending = WriteStatus('trip_save', 'Day two', 'failed')
        for text in ('I have not saved your trip for day two.', 'Day two is not saved.', 'Is day two saved?',
                     'If day two is saved, check the app.', '第二天还没保存。', '第二天已保存吗？', '如果第二天已保存，请查看。'):
            self.check_claim(text, False, TRIP, pending)

    def test_failed_second_write_and_repeated_false_claim_end_conservatively(self):
        from cj_api.lio_harness.data import write_action
        from cj_api.lio_harness.ports import perform
        from cj_api.lio_harness.testing import MemoryWrites

        first = write_action(REQUEST, 'trip_save', 'Day one', 'day:1', {'day': 1})
        second = write_action(REQUEST, 'trip_save', 'Day two', 'day:2', {'day': 2})
        port = MemoryWrites(fail={second.key})
        writes = (perform(port, first), perform(port, second))
        self.assertEqual([w.state for w in writes], ['done', 'failed'])
        claim = 'I have saved your trip for day two.'
        result = handle_turn(REQUEST, ports([claim, claim], state=TurnState(writes=writes), writes=port))
        self.assertEqual(result.trace['outcome'], 'conservative')
        self.assertNotIn(claim, result.reply.text)
        self.assertEqual(port.submitted, [first.key, second.key])
        self.assertEqual(port.writes, 1)
