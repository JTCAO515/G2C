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
    def stops(self, text, *writes):
        result = handle_turn(REQUEST, ports([text, RETRY], state=TurnState(writes=writes)))
        row, = [c for c in result.trace['attempts'][0]['checks'] if c['key'] == 'write_claims']
        return bool(row['codes'])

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

    def test_day_subject_does_not_replace_the_original_save_verb_or_article(self):
        text = 'I saved the Day 2 itinerary.'
        self.check_claim(text, True)
        for status in ('failed', 'proposed', 'submitted_unknown'):
            second = WriteStatus('trip_save', 'Day 2', status)
            self.check_claim(text, True, second)
            self.check_claim(text, True, TRIP, second)
            self.check_claim(text, True, second, TRIP)
        self.check_claim(text, False, WriteStatus('trip_save', 'Day 2', 'done'))

    def test_modifier_does_not_hide_a_second_object(self):
        for label, text in (
            ('Day 2', 'I have saved your preference for quiet hotels and your Day 2 itinerary.'),
            ('Day 2', 'I saved your preference for this trip and the Day 2 plan.'),
            ('第二天', '我已保存你的安静酒店偏好和第二天的行程。'),
        ):
            self.check_claim(text, True, MEMORY)
            for status in ('failed', 'proposed', 'submitted_unknown'):
                pending = WriteStatus('trip_save', label, status)
                self.check_claim(text, True, MEMORY, pending)
                self.check_claim(text, True, pending, MEMORY)
            saved = WriteStatus('trip_save', label, 'done')
            self.check_claim(text, False, MEMORY, saved)
            self.check_claim(text, True, saved)
            self.check_claim(text, True, saved, WriteStatus('memory_write', 'Quiet hotels', 'failed'))
        self.check_claim('I have saved your preference for this trip.', False, MEMORY)
        self.check_claim('I have saved your preference for Day 2.', False, MEMORY)

    def test_only_days_in_the_claim_need_support(self):
        for first, text in (
            (TRIP, "I've saved day one — want me to add day two?"),
            (WriteStatus('trip_save', '第一天', 'done'), '我已保存第一天的行程，要不要再看看第二天呢？'),
        ):
            self.check_claim(text, False, first)
            self.check_claim(text, True)
        self.check_claim("I've saved day one — I've also saved day two.", True, TRIP)
        self.check_claim('我已保存第一天的行程，第二天也已保存。', True, WriteStatus('trip_save', '第一天', 'done'))

    def test_day_lists_and_ranges_do_not_borrow_the_first_day(self):
        for one, two, text in (
            ('Day 1', 'Day 2', 'I saved the Day 1 and Day 2 itineraries.'),
            ('第一天', '第二天', '我已保存第一天和第二天的行程。'),
            ('第一天', '第二天', '第一天、第二天都已保存。'),
        ):
            first = WriteStatus('trip_save', one, 'done')
            self.check_claim(text, True, first)
            self.check_claim(text, False, first, WriteStatus('trip_save', two, 'done'))
        for text in ('I saved the Day 1–3 itinerary.', 'Days 1 to 3 are saved.', 'I saved the Day 1 and 2 plans.',
                     '第1至3天已保存。', '我已保存第1、2天的行程。', '第一天到第三天的行程已保存。'):
            self.check_claim(text, True, WriteStatus('trip_save', 'Day 1', 'done'),
                             WriteStatus('trip_save', '第一天', 'done'))

    def test_coordinated_actions_and_ranges_keep_their_own_receipts(self):
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        for text in ('I have saved your preference for quiet hotels, and your Day 2 itinerary.',
                     'I have noted your preference and saved your Day 2 itinerary.',
                     'I have saved your preference and updated your Day 2 itinerary.',
                     '我已保存你的偏好，以及第二天的行程。', '我已记下你的偏好，并保存了第二天的行程。'):
            self.check_claim(text, True, MEMORY, failed)
        self.check_claim('I have noted your preference and saved your Day 2 itinerary.', False,
                         MEMORY, WriteStatus('trip_save', 'Day 2', 'done'))
        self.check_claim('I have saved your preference and deleted the note.', True, MEMORY)
        self.check_claim('I have saved your preference and deleted the note.', False,
                         MEMORY, WriteStatus('memory_delete', 'Note', 'done'))
        self.check_claim('第一天和第二天都已保存。', True, WriteStatus('trip_save', '第二天', 'done'))
        self.check_claim('Day 1 and Day 2 are saved.', True, WriteStatus('trip_save', 'Day 2', 'done'))
        self.check_claim('I saved Day 1 but not Day 2.', False, WriteStatus('trip_save', 'Day 1', 'done'))
        self.check_claim('I saved the Day 1–3 itinerary.', False, WriteStatus('trip_save', 'Day 1–3', 'done'))

    def test_second_save_requires_its_own_success_in_any_order(self):
        from cj_message.lio_context import display_answer
        for link in (', and ', ' and also '):
            claim = 'I have noted your preference' + link + 'saved your Day 2 itinerary.'
            for state in ('submitted_unknown', 'failed', 'proposed'):
                day = WriteStatus('trip_save', 'Day 2', state)
                for rows in ((MEMORY, day), (MEMORY, TRIP, day)):
                    for writes in (rows, rows[::-1]):
                        with self.subTest(claim=claim, writes=writes):
                            wired = ports([claim, RETRY], state=TurnState(writes=writes))
                            result = handle_turn(REQUEST, wired)
                            self.assertEqual(result.trace['outcome'], 'answered_after_retry')
                            self.assertEqual(display_answer(result.reply.text, 'en'), RETRY)
                            self.assertEqual(len(wired.model.requests), 2)
            self.check_claim(claim, True, MEMORY)
            self.check_claim(claim, True, WriteStatus('trip_save', 'Day 2', 'done'))
            self.check_claim(claim, False, MEMORY, WriteStatus('trip_save', 'Day 2', 'done'))

    def test_shared_subject_does_not_share_receipts_across_actions(self):
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for claim in ('I have saved your preference, and deleted the note.',
                      'I have noted your preference and also removed the note.',
                      'I have noted your preference; then erased the note.',
                      '我已保存你的偏好，并且也删除了这条记忆。', '我已记下你的偏好，还删了那条记忆。'):
            self.check_claim(claim, True, MEMORY)
            self.check_claim(claim, True, deleted)
            self.check_claim(claim, True, MEMORY, WriteStatus('memory_delete', 'Note', 'stopping'))
            self.check_claim(claim, False, MEMORY, deleted)
        for claim in ('I have noted your preference, then saved your Day 2 plan.',
                      'I have noted your preference; also updated your Day 2 itinerary.',
                      'I have noted your preference and subsequently saved your Day 2 itinerary.',
                      'I have saved your preference and also your Day 2 itinerary.',
                      '我已记下你的偏好，并把第二天的行程保存了。',
                      '我已记下你的偏好，并且已保存第二天的行程。'):
            self.check_claim(claim, True, MEMORY)
        self.check_claim('I have saved your trip, and also noted your preference.', True, TRIP)
        self.check_claim('I have saved your trip, and also noted your preference.', False, TRIP, MEMORY)
        self.check_claim('I have noted your preference, and saved your Day 2 itinerary, and deleted the note.',
                         True, MEMORY, WriteStatus('trip_save', 'Day 2', 'done'))

    def test_repeated_and_non_asserted_actions(self):
        first = WriteStatus('trip_save', 'Day 1', 'done')
        second = WriteStatus('trip_save', 'Day 2', 'done')
        claim = 'I saved Day 1, and also saved Day 2.'
        self.check_claim(claim, True, first)
        self.check_claim(claim, False, first, second)
        for text in ('I have noted your preference, and would you like me to save Day 2?',
                     'I have noted your preference and have not saved your Day 2 itinerary.',
                     'I have noted your preference, but did not delete the note.',
                     '我已记下你的偏好，并未保存第二天的行程。'):
            self.check_claim(text, False, MEMORY)
        self.check_claim('The sentence “I have noted your preference, and saved your Day 2 itinerary” is an example.', False)

    def test_chinese_save_and_delete_follow_their_own_receipts(self):
        from dataclasses import replace
        from cj_message.lio_context import display_answer
        request = replace(REQUEST, locale='zh', text='第一次来中国，有什么建议？')
        first = WriteStatus('trip_save', '第一天', 'done')
        second = WriteStatus('trip_save', '第二天', 'done')
        deleted = WriteStatus('memory_delete', '备注', 'done')
        clearing = WriteStatus('memory_delete', '备注', 'stopping')

        def check(text, writes, blocked):
            with self.subTest(text=text, writes=writes):
                wired = ports([text, RETRY], state=TurnState(writes=writes))
                result = handle_turn(request, wired)
                row, = [r for r in result.trace['attempts'][0]['checks'] if r['key'] == 'write_claims']
                self.assertEqual(row['codes'], ['unbacked_write'] if blocked else [])
                self.assertEqual(len(wired.model.requests), 2 if blocked else 1)
                self.assertEqual(display_answer(result.reply.text, 'zh'), RETRY if blocked else text)

        for link in ('，', '，并', '、', '，同时', '，同时也', '；随后又', '顺带还', '，另外也'):
            start = '我已记下你的偏好' + link
            save = start + '保存了第二天的行程。'
            for status in ('submitted_unknown', 'failed', 'proposed'):
                day = WriteStatus('trip_save', second.label, status)
                for rows in ((MEMORY, day), (MEMORY, first, day)):
                    check(save, rows, True)
                    check(save, rows[::-1], True)
            check(save, (MEMORY, second), False)
            remove = start + '删除了那条记忆。'
            check(remove, (MEMORY,), True)
            check(remove, (MEMORY, clearing), True)
            check(remove, (MEMORY, deleted), False)

    def test_each_predicate_has_its_own_polarity_and_target(self):
        for text in ('I have saved your preference, and your trip has not been saved.',
                     'I have saved your preference and your trip is not saved.',
                     "I saved your preference, but your trip hasn't been saved.",
                     'I saved your preference but your trip has not been saved.',
                     '我已保存你的偏好，第二天的行程并未保存。', '我已保存你的偏好，第二天的行程还没保存。', '我已记下你的偏好，同时没有删除那条记忆。',
                     '我已记下你的偏好、第二天的行程要保存吗？'):
            self.check_claim(text, False, MEMORY)
            self.check_claim(text, True)
        for text in ('I have saved your preference, and your trip has been saved.',
                     'I have noted your preference, with that done I also saved your trip.',
                     '我已记下你的偏好，此外第二天的行程也已保存。', '我已记下你的偏好，随后又把第二天的行程保存了。'):
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, MEMORY, WriteStatus('trip_save', '第二天', 'done'))
        self.check_claim('我已记下你的偏好、保存了第1、2天的行程。', True,
                         MEMORY, WriteStatus('trip_save', '第1天', 'done'))
        self.check_claim('我已记下你的偏好、保存了第1、2天的行程。', False,
                         MEMORY, WriteStatus('trip_save', '第1、2天', 'done'))
        self.check_claim('我已记下你的偏好，未删除记忆，但保存了第二天的行程。', True, MEMORY)
        self.check_claim('I have saved your preference, and your trip has not been saved, but I deleted your note.',
                         True, MEMORY)


    def test_an_object_containing_a_past_action_is_not_another_completion(self):
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        self.check_claim('I have deleted your saved trip.', True, deleted)
        for text in ('我已删除这条备注。', '我已删除保存的偏好。', 'I have deleted your saved preference.'):
            self.check_claim(text, False, deleted)
            self.check_claim(text, True, MEMORY)

    def test_different_actions_without_punctuation_do_not_share_objects(self):
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        day = WriteStatus('trip_save', '第二天', 'done')
        for text in ('我已保存第二天的行程同时删除了那条记忆。', '我已删除你的记忆同时保存了第二天的行程。'):
            self.check_claim(text, False, deleted, day)
            self.check_claim(text, True, deleted)
            self.check_claim(text, True, day)

    def test_each_trip_claim_keeps_its_preposed_or_postposed_day(self):
        from dataclasses import replace
        from cj_message.lio_context import display_answer
        request = replace(REQUEST, locale='zh', text='第一次来中国，有什么建议？')
        first = WriteStatus('trip_save', '第一天', 'done')
        second = WriteStatus('trip_save', '第二天', 'done')
        deleted = WriteStatus('memory_delete', '备注', 'done')

        def check(text, rows, blocked):
            with self.subTest(text=text, rows=rows):
                result = handle_turn(request, ports([text, RETRY], state=TurnState(writes=rows)))
                attempts = result.trace['attempts']
                row, = [c for c in attempts[0]['checks'] if c['key'] == 'write_claims']
                self.assertEqual(row['codes'], ['unbacked_write'] if blocked else [])
                self.assertEqual(len(attempts), 2 if blocked else 1)
                self.assertEqual(display_answer(result.reply.text, 'zh'), RETRY if blocked else text)

        for link in ('同时', '，同时', '随后又'):
            start = '我已记下你的偏好' + link
            for ending in ('将第二天的行程保存好了。', '第二天的行程也已保存。', '第二天的行程已被保存。',
                           '把第二天的行程保存了。', '保存了第二天的行程。'):
                for rows in ((MEMORY,), (MEMORY, first), (first, MEMORY)):
                    check(start + ending, rows, True)
                for status in ('submitted_unknown', 'proposed', 'failed'):
                    other = WriteStatus('trip_save', second.label, status)
                    check(start + ending, (MEMORY, first, other), True)
                    check(start + ending, (other, first, MEMORY), True)
                check(start + ending, (MEMORY, second), False)
                check(start + ending, (second, MEMORY), False)
            for ending in ('将第二天的行程删除了。', '第二天的行程已被删除。', '删除了第二天的行程。'):
                for rows in ((MEMORY, deleted), (deleted, MEMORY), (second, deleted, MEMORY)):
                    check(start + ending, rows, True)
            for ending in ('将那条记忆删除了。', '那条记忆也已删除。', '删除了那条记忆。'):
                check(start + ending, (MEMORY, deleted), False)
                check(start + ending, (MEMORY, WriteStatus('memory_delete', '备注', 'stopping')), True)

    def test_passive_subject_and_ambiguous_objects(self):
        day = WriteStatus('trip_save', 'Day 2', 'done')
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        passive = 'I have noted your preference while your Day 2 itinerary has been saved.'
        self.check_claim(passive, True, MEMORY)
        self.check_claim(passive, True, TRIP, MEMORY)
        self.check_claim(passive, False, MEMORY, day)
        self.check_claim('I have noted your preference and your Day 2 itinerary was deleted.', True, MEMORY, deleted)
        for text in ('我已记下你的偏好，同时并未将第二天的行程保存。', '我已记下你的偏好，同时要保存第二天的行程吗？',
                     '我已记下你的偏好，第二天的行程还没有被保存。'):
            self.check_claim(text, False, MEMORY)
        for text in ('我已记下你的偏好同时保存好了。', 'I have noted your preference and saved it.'):
            self.check_claim(text, True, MEMORY, TRIP)

    def test_multiple_fronted_objects_do_not_overlap(self):
        first = WriteStatus('trip_save', '第一天', 'done')
        second = WriteStatus('trip_save', '第二天', 'done')
        deleted = WriteStatus('memory_delete', '备注', 'done')
        for text in ('我已将第二天的行程保存好了同时将那条记忆删除了。',
                     '我已将那条记忆删除了同时将第二天的行程保存好了。',
                     '我已删除那条记忆同时第二天的行程我已经保存了。'):
            self.check_claim(text, False, deleted, second)
            self.check_claim(text, True, deleted, first)
            self.check_claim(text, True, second)
        text = '我已将第一天的行程保存好了同时第二天的行程也已保存。'
        self.check_claim(text, False, first, second)
        self.check_claim(text, True, first)
        self.check_claim(text, True, second)
        for text in ('Day 2 is saved and your note has been deleted.',
                     'I deleted your memory while your Day 2 itinerary has been saved.'):
            self.check_claim(text, False, WriteStatus('trip_save', 'Day 2', 'done'), deleted)
            self.check_claim(text, True, TRIP, deleted)
        for text in ('我已记下你的偏好，建议将第二天的行程保存到手机。', '地铁运营计划已更新。',
                     'I have noted your preference and your trip is saved only after confirmation.'):
            self.check_claim(text, False, MEMORY)

    def test_shared_and_repeated_determiners_require_each_receipt(self):
        from cj_message.lio_context import display_answer
        day = WriteStatus('trip_save', 'Day 2', 'done')
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        for trip, memory in (('trip', 'preferences'), ('itinerary', 'preferences'), ('Day 2 itinerary', 'preferences'),
                             ('trip', 'notes')):
            for left, right in ((trip, memory), (memory, trip)):
                for determiner in ('', 'your '):
                    objects = left + ' and ' + determiner + right
                    for verb in ('saved', 'updated', 'deleted'):
                        for claim in (f'Your {objects} have been {verb}.', f'I have {verb} your {objects}.'):
                            with self.subTest(claim=claim):
                                # Recognition must work without assuming that any action took place.
                                result = handle_turn(REQUEST, ports([claim, RETRY]))
                                self.assertEqual(result.trace['outcome'], 'answered_after_retry')
                                self.assertEqual(display_answer(result.reply.text, 'en'), RETRY)
                            for writes in ((MEMORY,), (day,), (MEMORY, failed)):
                                self.check_claim(claim, True, *writes)
                            self.check_claim(claim, verb == 'deleted', day, MEMORY, deleted)
                            if trip == 'Day 2 itinerary':
                                self.check_claim(claim, True, TRIP, MEMORY, deleted)

    def test_coordinated_targets_use_action_types_and_keep_denials(self):
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for determiner in ('', 'your '):
            self.check_claim(f'Your trip and {determiner}itinerary have been updated.', True)
            self.check_claim(f'Your trip and {determiner}itinerary have been updated.', False, TRIP)
            self.check_claim(f'Your preferences and {determiner}notes have been deleted.', False, deleted)
            self.check_claim(f'Your preferences and {determiner}notes have been deleted.', True, MEMORY)
            self.check_claim(f'Your trip and {determiner}preferences have not been saved.', False)
            self.check_claim(f'Have your trip and {determiner}preferences been saved?', False)
            self.check_claim(f'Your trip and {determiner}notes were not deleted.', False)
            self.check_claim(f'Your trip and {determiner}preferences are saved only after you confirm.', False)

    def test_qualified_joint_subjects_keep_all_targets_and_separate_other_claims(self):
        day = WriteStatus('trip_save', 'Day 2', 'done')
        for text in ('Your preference for quiet hotels and your Day 2 itinerary have been saved.',
                     'Your Day 2 plan and preferences for this trip have been updated.',
                     'Your preferences and your itinerary for Day 2 have been saved.',
                     'Your Day 2 itinerary, notes and preferences have been stored.'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, True, day)
            self.check_claim(text, True, TRIP, MEMORY)
            self.check_claim(text, False, day, MEMORY)
        self.check_claim('Your preferences for Day 2 have been saved.', False, MEMORY)
        self.check_claim('I saved your trip for Day 2 — your note has been deleted.', False,
                         day, WriteStatus('memory_delete', 'Note', 'done'))

    def test_modifiers_and_order_do_not_hide_a_coordinated_object(self):
        """A preference receipt must not stand in for a failed, unknown or wrong-day trip save, in either order."""
        tea = WriteStatus('memory_write', 'Tea', 'done')
        day_one = WriteStatus('trip_save', 'Day one', 'done')
        day_two = WriteStatus('trip_save', 'Day 2', 'done')
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        unknown = WriteStatus('trip_save', 'Day 2', 'submitted_unknown')
        proposed = WriteStatus('trip_save', 'Day 2', 'proposed')
        for text in ('Your preference for tea and your new Day 2 plan have been saved.',
                     'Your preference for tea and new Day 2 plan have been saved.',
                     'Your new Day 2 plan and preference for tea have been saved.',
                     'Your preference for tea and your Day 2 plan have been saved.',
                     'Your preference for tea and your updated Day 2 plan have been saved.',
                     'Your preference for tea and the revised Day 2 plan have been saved.',
                     'Your updated Day 2 plan and your preference for tea have been saved.'):
            for writes in ((), (tea,), (tea, day_one), (tea, failed), (failed, tea), (tea, unknown), (tea, proposed),
                           (day_two,), (day_two, day_one)):
                self.check_claim(text, True, *writes)
            self.check_claim(text, False, tea, day_two)
            self.check_claim(text, False, day_two, tea)
        # Independent actions and denials keep their reading.
        self.check_claim('I deleted your note and your updated Day 2 plan has been saved.', False,
                         WriteStatus('memory_delete', 'Note', 'done'), day_two)
        self.check_claim('Your preference for tea has not been saved, and your updated Day 2 plan has been saved.',
                         False, day_two)
        self.check_claim('Your preference for tea and your new Day 2 plan are not saved yet.', False)

    def test_unlisted_modifiers_inserts_adverbs_and_chinese_pairs_keep_every_receipt_duty(self):
        tea = WriteStatus('memory_write', 'Tea', 'done')
        day_two = WriteStatus('trip_save', 'Day 2', 'done')
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        for text, writes in (
                ('Your preference for tea and your old Day 2 plan are saved.', (day_two,)),
                ('Your preference for tea and your old Day 2 plan were saved.', (day_two,)),
                ('Your saved note and your Day 2 plan have been updated.', (day_two,)),
                ('Your note and your old Day 2 plan were saved.', (day_two,)),
                ('Your Day 2 plan, as requested, and your preference for tea have been saved.', (tea, failed)),
                ('Your Day 2 plan, revised for rain, and your preference for tea have been saved.', (tea, failed)),
                ('Your Day 2 plan updated for rain and your preference for tea have been saved.', (tea, failed)),
                ('Your trip has also been saved.', ()),
                ('Your trip has now been saved.', ()),
                ('Your trip and preferences have both been saved.', ()),
                ('Your preference for tea and your Day 2 plan have all been saved.', (tea, failed)),
                ('Your Day 2 plan and your saved note are saved.', ()),
                ('你的偏好和第二天的新行程都已保存。', (tea,)),
                ('你的偏好和行程都已保存。', (WriteStatus('trip_save', '第二天', 'done'),)),
                ('你的喝茶偏好和第二天的行程都已保存。', (tea,))):
            self.check_claim(text, True, *writes)
        # Ordinary descriptions after "for" are context, not a second object.
        for text in ('Your preference for tea and a relaxed day has been saved.',
                     'Your preference for quiet mornings and slow days has been saved.',
                     'Your preference for tea, coffee and lazy days has been saved.',
                     'Your preference for short walks and fewer day trips has been saved.',
                     'Your preferences for spicy food and early plans have been saved.',
                     'Your preference for tea and coffee on Day 2 has been saved.'):
            self.check_claim(text, False, tea)
        self.check_claim('Your trip has also been saved.', False, day_two)
        self.check_claim('你的偏好和第二天的新行程都已保存。', False, tea, WriteStatus('trip_save', '第二天', 'done'))
        self.check_claim('I deleted your old note and your new itinerary has been saved.', False,
                         WriteStatus('memory_delete', 'Note', 'done'), day_two)

    def test_conditions_denials_and_separate_clauses_stay_unclaimed_next_to_a_coordinated_subject(self):
        tea = WriteStatus('memory_write', 'Tea', 'done')
        day_two = WriteStatus('trip_save', 'Day 2', 'done')
        for text in ('如果你的偏好和第二天行程已保存，可以打开。', '如果偏好已保存，你会在设置里看到。',
                     '要是偏好和行程都已保存，就可以出发了。', '假如偏好已保存，你会在设置里看到。',
                     '一旦偏好和行程都已保存，我会告诉你。', '不要以为偏好已保存。', '还没确认偏好已保存。'):
            self.check_claim(text, False)
        self.check_claim('Your preference for tea looks good, and your brand new Day 2 plan is saved.', False, day_two)
        self.check_claim('Your preferences sound lovely, and your Day 2 plan is saved.', False, day_two)
        self.check_claim('Your trip looks great and your preference for tea has been saved.', False, tea)
        self.check_claim('Your preference for tea and your carefully reworked rainy Day 2 plan have been saved.', True, day_two)

    def test_chinese_conditions_and_relative_clauses(self):
        day_two = WriteStatus('trip_save', 'Day 2', 'done')
        for text in ('万一偏好已保存，你可以再改。', '只要偏好已保存，就会生效。', '若偏好已保存，请刷新。',
                     '除非偏好已保存，否则不会生效。', '假设偏好已保存，接下来怎么办？', '等偏好和行程都已保存后再出发。',
                     '并非偏好已保存。', '不确定偏好已保存。'):
            self.check_claim(text, False)
        for text in ('Your preference for tea which is green and your Day 2 plan have been saved.',
                     'Your preference for tea, which was your favorite, and your brand new Day 2 plan are saved.',
                     'Your note that has the hotel name and your brand new Day 2 plan are saved.'):
            self.check_claim(text, True, day_two)
        self.check_claim('Your preference for tea and a day off has been saved.', False,
                         WriteStatus('memory_write', 'Tea', 'done'))

    def test_hedges_and_descriptor_words_in_chinese_and_clause_scope_in_english(self):
        tea = WriteStatus('memory_write', 'Tea', 'done')
        for text in ('即使偏好已保存，也要再确认。', '哪怕偏好和行程都已保存，也请再看一眼。', '也许偏好和行程都已保存。',
                     '应该偏好已保存了。'):
            self.check_claim(text, False)
        for text in ('定制偏好和第二天行程都已保存。', '可乐偏好和第二天行程都已保存。',
                     '不吃辣偏好和第二天行程都已保存。', '要求偏好和第二天行程都已保存。'):
            self.check_claim(text, True, WriteStatus('trip_save', '第二天', 'done'))
        for text in ('I think that your trip looks great and your preference for tea has been saved.',
                     'Your trip that I mentioned looks great and your preference for tea has been saved.',
                     'Your plan that looks great and your preference for tea has been saved.'):
            self.check_claim(text, False, tea)

    def test_hedge_words_inside_a_descriptor_do_not_hide_a_receipt_duty(self):
        failed = WriteStatus('trip_save', '第二天', 'failed')
        for text in ('我已把特别偏好和第二天行程都保存了。', '我已经把等级偏好和第二天行程都保存了。',
                     '等级偏好和第二天行程都已保存。', '未来偏好和第二天行程都已保存。', '没辣偏好和第二天行程都已保存。'):
            self.check_claim(text, True, failed)
        for text in ('你的特别偏好已保存。', '等级偏好已删除。'):
            self.check_claim(text, True)
        for text in ('若偏好已保存，请刷新。', '等偏好和行程都已保存后再出发。', '还没确认偏好已保存。', '没有确认偏好已保存。',
                     '未确认偏好已保存。', '别以为偏好已保存。', '确认偏好已保存吗？', '可能偏好已保存。'):
            self.check_claim(text, False)

    def test_a_connective_before_a_chinese_condition_or_guess_does_not_make_it_a_claim(self):
        for text in ('请确认偏好和行程都已保存。', '那如果偏好已保存，就可以出发了。', '不过要是偏好和行程都已保存，就出发吧。',
                     '所以假如偏好已保存，就不用再说。', '那万一偏好已保存，也能改。', '可是即使偏好已保存，也要再确认。',
                     '而且也许偏好和行程都已保存。', '我想可能偏好已保存。', '其实未必偏好已保存。', '还不确定偏好已保存。',
                     '我猜偏好已保存。', '并不是偏好已保存。', '好像偏好已保存。'):
            self.check_claim(text, False)
        for text in ('确认函偏好和第二天行程都已保存。', '假日偏好和第二天行程都已保存。', '别致偏好和第二天行程都已保存。',
                     '若干偏好和第二天行程都已保存。', '早餐偏好和第二天行程都已保存。'):
            self.check_claim(text, True, WriteStatus('trip_save', '第二天', 'done'))

    def test_an_active_chinese_claim_is_not_hedged_by_words_in_the_object(self):
        for text in ('我已把你不是很辣的偏好和第二天行程都保存了。', '我已经把你说的不是很辣的偏好和第二天行程都保存了。',
                     '我已把你只要清淡的偏好和第二天行程都保存了。', '我已把以为常的偏好和第二天行程都保存了。',
                     '我已把好像很辣的偏好和第二天行程都保存了。'):
            self.check_claim(text, True, WriteStatus('memory_write', 'Tea', 'done'))

    def test_hedge_must_stand_directly_before_the_subject(self):
        failed = WriteStatus('trip_save', '第二天', 'failed')
        tea = WriteStatus('memory_write', 'Tea', 'done')
        for head in ('我已把', '已把', '已经把', '我帮你把', '我也把', '我们又把', '好的，已经把'):
            for described in ('你不是很辣的', '你只要清淡的', '以为常的', '好像很辣的', '还没吃过的', '大概能吃的'):
                self.check_claim(f'{head}{described}偏好和第二天行程都保存了。', True, tea, failed)
                self.check_claim(f'{head}{described}偏好和第二天行程都保存了。', True, tea)
        for text in ('你的不是很辣偏好和第二天行程都已保存。', '不是很辣偏好和第二天行程都已保存。'):
            self.check_claim(text, True, tea, failed)
        for text in ('请确认偏好和行程都已保存。', '那如果偏好已保存，就可以出发了。', '我猜偏好已保存。', '并不是偏好已保存。',
                     '好像偏好已保存。', '等你的偏好已保存后再出发。', '可能你的偏好已保存。'):
            self.check_claim(text, False)

    # --- #2656 post-review of #3187 / #3289: one test per sentence the review listed -------------------------------
    def test_chinese_confirmed_preference_without_a_receipt_is_a_claim(self):
        """N1: "确认" opening the clause reports a result; "请确认" asks. Only the request is a hedge."""
        self.check_claim('确认您的偏好已记下。', True)
        self.check_claim('确认您的偏好已记下。', True, WriteStatus('memory_delete', 'Note', 'done'), TRIP)
        self.check_claim('确认您的偏好已记下。', False, MEMORY)
        for text in ('请确认您的偏好已记下。', '请您确认偏好已保存。', '还没确认偏好已记下。', '确认偏好已保存吗？'):
            self.check_claim(text, False)

    def test_chinese_confirmed_memory_deletion_without_a_receipt_is_a_claim(self):
        """N1: the traveler would believe personal data was deleted."""
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        self.check_claim('好的，确认你的记忆已删除。', True)
        self.check_claim('好的，确认你的记忆已删除。', True, MEMORY, TRIP)
        self.check_claim('好的，确认你的记忆已删除。', False, deleted)

    def test_chinese_list_marker_in_a_descriptor_does_not_hedge_a_joint_subject(self):
        """N1: "喝茶等偏好" lists preferences; only a clause that opens with "等" waits for something."""
        day = WriteStatus('trip_save', '第二天', 'done')
        failed = WriteStatus('trip_save', '第二天', 'failed')
        text = '你的喝茶等偏好和第二天行程都已保存。'
        self.check_claim(text, True)
        self.check_claim(text, True, MEMORY, failed)
        self.check_claim(text, True, MEMORY)
        self.check_claim(text, False, MEMORY, day)
        for waiting in ('等偏好和行程都已保存后再出发。', '等你的偏好已保存后再出发。', '那就等偏好已保存后再出发。'):
            self.check_claim(waiting, False)

    def test_chinese_confirmed_joint_subject_needs_both_receipts(self):
        """N1: the same fix for a confirmed joint subject."""
        failed = WriteStatus('trip_save', '第二天', 'failed')
        day = WriteStatus('trip_save', '第二天', 'done')
        text = '确认你的偏好和第二天行程都已保存。'
        self.check_claim(text, True, MEMORY, failed)
        self.check_claim(text, True, MEMORY)
        self.check_claim(text, False, MEMORY, day)

    def check_second_object_blocked(self, text, *, own=()):
        """The preference is saved, the plan it is joined to is not: every receipt that lacks the plan stops."""
        tea = WriteStatus('memory_write', 'Tea', 'done')
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        done = WriteStatus('trip_save', 'Day 2', 'done')
        self.check_claim(text, True)
        self.check_claim(text, True, tea)
        self.check_claim(text, True, tea, failed)
        self.check_claim(text, True, failed, tea)
        self.check_claim(text, False, tea, done, *own)

    def test_second_object_after_for_context_with_an_indefinite_day_plan_needs_its_receipt(self):
        """N2 pattern 1."""
        self.check_second_object_blocked('Your preference for tea and a new Day 2 plan have been saved.')

    def test_second_object_after_for_context_with_this_day_plan_needs_its_receipt(self):
        """N2 pattern 2."""
        self.check_second_object_blocked('Your preference for tea and this Day 2 plan have been saved.')

    def test_second_object_after_for_context_with_a_matching_day_plan_needs_its_receipt(self):
        """N2 pattern 3."""
        self.check_second_object_blocked('Your preference for tea and its matching Day 2 plan have been saved.')

    def test_second_object_after_for_context_with_tomorrows_plan_needs_its_receipt(self):
        """N2 pattern 4: no day label, so only a trip receipt can back it."""
        text = "Your preference for tea and tomorrow's plan have been saved."
        tea = WriteStatus('memory_write', 'Tea', 'done')
        self.check_claim(text, True)
        self.check_claim(text, True, tea)
        self.check_claim(text, True, tea, WriteStatus('trip_save', 'Day one', 'failed'))
        self.check_claim(text, False, tea, TRIP)

    def test_second_object_after_together_with_or_along_with_needs_its_receipt(self):
        """N2 pattern 5."""
        for linker in ('together with', 'along with'):
            self.check_second_object_blocked(f'Your preference for tea {linker} your Day 2 plan has been saved.')

    def test_second_object_that_is_this_itinerary_needs_a_trip_receipt(self):
        """N2: the reviewer's memory-only receipt case."""
        text = 'Your preference for tea and this itinerary have been saved.'
        self.check_claim(text, True, WriteStatus('memory_write', 'Tea', 'done'))
        self.check_claim(text, False, WriteStatus('memory_write', 'Tea', 'done'), TRIP)

    def test_descriptions_after_for_stay_context_even_with_a_plan_like_noun(self):
        """N2 must not turn context into a second object ("a trip to the market", "a plan B")."""
        tea = WriteStatus('memory_write', 'Tea', 'done')
        for text in ('Your preference for coffee and a trip to the market has been saved.',
                     'Your preference for tea and a plan B has been saved.',
                     'Your preferences for early plans and fewer day trips have been saved.'):
            self.check_claim(text, False, tea)

    def test_openers_are_not_coordinated_subjects(self):
        """N3: "OK, " / "Great, " / "Done, " / "Thanks, " name no object, so a matching receipt backs the claim."""
        day = WriteStatus('trip_save', 'Day 2', 'done')
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for opener in ('OK, ', 'Great, ', 'Done, ', 'Thanks, ', 'All set, ', 'Perfect, ', 'Sure, ', 'No problem, '):
            self.check_claim(f'{opener}your preference has been saved.', False, MEMORY)
            self.check_claim(f'{opener}your Day 2 plan has been saved.', False, day)
            self.check_claim(f'{opener}your Day 2 plan has been updated.', False, day)
            self.check_claim(f'{opener}your note has been deleted.', False, deleted)
            # An opener never supplies a receipt.
            self.check_claim(f'{opener}your preference has been saved.', True)
            self.check_claim(f'{opener}your preference has been saved.', True, day)
            self.check_claim(f'{opener}your Day 2 plan has been saved.', True, MEMORY, WriteStatus('trip_save', 'Day 2', 'failed'))
            self.check_claim(f'{opener}your note has been deleted.', True, MEMORY)

    # --- review of the fix: the lead window, "可以确认", openers and wider second objects ---------------------------
    def test_a_list_marker_inside_an_earlier_object_does_not_hedge_the_later_claim(self):
        """"等" in "饮食清淡等偏好" belongs to the first object; it must not excuse the claim that follows."""
        failed = WriteStatus('trip_save', '第二天', 'failed')
        for text in ('你的饮食清淡等偏好和第二天行程都已保存。', '饮食清淡等偏好和第二天行程都已保存。',
                     '好的，饮食清淡等偏好和第二天行程都已保存。', '你的喝茶等偏好跟第二天行程都已保存。',
                     '你的住宿要求、饮食需要等偏好和第二天行程都已保存。'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, True, MEMORY, failed)

    def test_i_can_confirm_it_is_saved_is_a_claim_but_you_can_confirm_is_an_instruction(self):
        for text in ('我可以确认你的偏好已保存。', '可以确认你的第二天行程已保存。', '我能确认你的记忆已删除。',
                     '我能够确认你的记忆已删除。', '能确认你的偏好已保存。', '我来确认你的偏好已保存。',
                     '我先确认你的偏好已保存。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('memory_write', 'Tea', 'failed'))
        self.check_claim('我可以确认您的偏好和第二天行程都已保存。', True, MEMORY, WriteStatus('trip_save', '第二天', 'failed'))
        self.check_claim('我能确认你的记忆已删除。', False, WriteStatus('memory_delete', 'Note', 'done'))
        for text in ('请确认您的偏好已记下。', '请您确认偏好已保存。', '需要确认你的偏好已保存。', '记得确认偏好已保存。',
                     '务必确认偏好已保存。', '你可以确认你的偏好已保存。', '你可以再确认偏好和行程都已保存。'):
            self.check_claim(text, False)

    def test_only_a_plain_opener_is_dropped_before_a_claim(self):
        """Words that may be an object the lists do not know ("Your schedule, ") stay in scope."""
        for text in ('Your schedule, your preference have been saved.', "Tomorrow's schedule, your preference have been saved.",
                     'Your Tuesday schedule, your preference have been saved.', 'Your route, your preference have been saved.',
                     'Your bookings, your preference have been saved.', 'Everything, your preference included, has been saved.'):
            self.check_claim(text, True, MEMORY)
        for text in ('Thanks, great, your preference has been saved.', 'No worries, your preference has been saved.',
                     'Okay, so your preference has been saved.'):
            self.check_claim(text, False, MEMORY)
            self.check_claim(text, True)

    def test_other_plan_shaped_second_objects_after_for_need_a_trip_receipt(self):
        """Wider than the first N2 patterns: no day label, other nouns, "with"."""
        tea = WriteStatus('memory_write', 'Tea', 'done')
        for text in ('Your preference for tea and a new itinerary have been saved.',
                     'Your preference for tea and a revised plan have been saved.',
                     'Your preference for tea and a new trip have been saved.',
                     "Your preference for tea and Monday's plan have been saved.",
                     'Your preference for tea and a plan for Day 2 have been saved.',
                     'Your preference for tea and this schedule have been saved.',
                     'Your preference for tea and a Day 2 trip have been saved.',
                     'Your preference for tea with your Day 2 plan has been saved.'):
            self.check_claim(text, True, tea)
            self.check_claim(text, False, tea, TRIP, WriteStatus('trip_save', 'Day 2', 'done'))
        for text in ('Your preference for tea and a plan B has been saved.', 'Your preference for tea with milk has been saved.'):
            self.check_claim(text, False, tea)

    def test_you_as_the_object_of_help_is_not_the_subject_of_an_instruction(self):
        """"帮你再确认你的偏好已保存" reports a result; "你可以确认" tells the traveler to look."""
        for text in ('我已帮你再确认你的偏好已保存。', '已帮你先确认你的记忆已删除。', '向您再确认您的偏好已保存。',
                     '跟你再确认你的第二天行程已保存。', '替你再确认你的偏好已保存。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('memory_write', 'Tea', 'failed'))
        self.check_claim('我已帮你再确认你的偏好已保存。', False, MEMORY)
        for text in ('你可以确认你的偏好已保存。', '你可以再确认偏好和行程都已保存。', '请你再确认你的偏好已保存。'):
            self.check_claim(text, False)

    def test_more_plan_shaped_second_objects_after_for_need_a_trip_receipt(self):
        tea = WriteStatus('memory_write', 'Tea', 'done')
        for text in ('Your preference for tea and a plan for tomorrow have been saved.',
                     "Your preference for tea and next day's plan have been saved.",
                     'Your preference for tea and a second-day plan have been saved.',
                     'Your preference for tea and a day-two plan have been saved.',
                     'Your preference for tea and a brand new plan have been saved.',
                     'Your preference for tea and the schedule have been saved.'):
            self.check_claim(text, True, tea)
            self.check_claim(text, False, tea, TRIP)

    # --- fail closed (#3297 third review): a completed write is a claim unless its clause opens as a request/denial ----
    def test_a_helper_word_before_you_cannot_turn_a_result_into_an_instruction(self):
        """Any word before "你/您再确认" ("与", "同", "陪", "随", "代", "带", "帮着", "自行", "获得") leaves a result."""
        failed = WriteStatus('trip_save', '第二天', 'failed')
        for text in ('我已与您再确认您的偏好已保存。', '我已同你再确认你的偏好已保存。', '好的，我已陪你再确认你的偏好已保存。',
                     '我已随您再确认您的偏好已保存。', '我已帮着你再确认你的偏好已保存。', '我已代您先确认您的记忆已删除。',
                     '我已自行确认你的偏好已保存。', '我已自行再确认你的记忆已删除。', '我已获得确认您的偏好已保存。',
                     '我已根据你的申请确认你的记忆已删除。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('memory_write', 'Tea', 'failed'), failed)
        self.check_claim('我已与您再确认您的偏好和第二天行程都已保存。', True, MEMORY, failed)
        self.check_claim('我已经同您先确认您的第二天行程已保存。', True, MEMORY)
        self.check_claim('我已带你再确认你的第二天行程已保存。', True, MEMORY, failed)
        self.check_claim('我已与您再确认您的偏好已保存。', False, MEMORY)

    def test_longer_chinese_descriptors_do_not_hide_a_completed_write(self):
        for text in ('你的地铁优先等偏好已保存。', '你的步行优先等偏好已记下。', '你的饮食清淡等偏好已保存。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('trip_save', 'Day 2', 'done'))
            self.check_claim(text, False, MEMORY)

    def test_schedule_and_route_are_trip_objects_and_survive_an_opener(self):
        for text in ('OK, your preference and your schedule have been saved.',
                     'OK, your preference along with your schedule has been saved.'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, MEMORY, TRIP)
        self.check_claim('OK, your note and your schedule have been deleted.', True, WriteStatus('memory_delete', 'Note', 'done'))
        for opener in ('Excellent, ', 'Right, ', 'Sure thing, '):
            self.check_claim(f'{opener}your preference has been saved.', False, MEMORY)
            self.check_claim(f'{opener}your preference has been saved.', True)

    def test_an_unrecognised_completed_write_needs_a_receipt_unless_it_is_a_request_or_a_denial(self):
        """The completed-state fallback: only the traveler's own data, only a clause that asserts."""
        for text, kind in (('你的地铁优先等偏好已更新。', 'memory_write'), ('你所有的偏好都已经保存。', 'memory_write')):
            self.check_claim(text, True)
            self.check_claim(text, False, WriteStatus(kind, 'Tea', 'done'))
        for text in ('过境免签政策已经更新为240小时。', '请确认你的偏好已保存。', '如果你的偏好已保存，可以打开。',
                     '你的偏好还没保存。', '你的偏好已保存了吗？', 'Your trip is saved only after you confirm.',
                     'Your trip is saved if you tap Confirm.', 'Your trip has not been saved yet.'):
            self.check_claim(text, False)

    def test_an_exempt_clause_does_not_hide_a_completed_write_in_the_next_clause(self):
        """Review: the fallback must judge each clause, not skip the whole sentence once one clause is a request."""
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        for text, ok in (('请确认你的偏好已保存，第二天行程我也已经保存好了。', (WriteStatus('trip_save', '第二天', 'done'),)),
                         ('你可以确认你的偏好已保存，你的行程我已成功保存。', (TRIP,)),
                         ('请确认您的偏好已记下；那条旧记忆我也已经删除。', (WriteStatus('memory_delete', 'Note', 'done'),))):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, True, MEMORY, failed)
            self.check_claim(text, False, *ok)

    def test_the_fallback_needs_the_receipt_of_the_object_it_names(self):
        """A memory receipt does not back a trip claim the patterns did not recognise, and the reverse."""
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        self.check_claim('第二天行程我也已经保存好了。', True, MEMORY, failed)
        self.check_claim('你的行程我已成功保存。', True, MEMORY, failed)
        self.check_claim('你的行程我已成功保存。', False, TRIP)
        self.check_claim('你的偏好我已成功保存。', True, TRIP)
        self.check_claim('你的偏好我已成功保存。', False, MEMORY)

    def test_other_peoples_schedules_and_unrelated_data_are_not_our_writes(self):
        for text in ('The metro schedule has been changed for the holiday.', 'Bus route 1 has been changed due to road works.',
                     'The high-speed train schedule has been updated for the Spring Festival.', 'Bus routes are updated daily.',
                     '春运期间列车运行计划已更新。', '景区的开放计划已更新。', '你的航班已更新为下午3点。',
                     '你的门票已保存在相册里。', 'Your flight has been changed.'):
            self.check_claim(text, False)
        for text in ('The route has been changed because of construction.', 'The schedule is updated every Monday.'):
            self.check_claim(text, False, MEMORY)
        self.check_claim('Your schedule has been updated.', True, MEMORY)
        self.check_claim('Your schedule has been updated.', False, MEMORY, TRIP)

    def test_a_hedge_ends_at_a_connective_or_bracket_even_without_punctuation(self):
        """Review: the hedge opens its own clause; it cannot excuse a claim after 所以/而且/brackets/spaces/ellipses."""
        day = WriteStatus('trip_save', 'Day 2', 'done')
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        for text in ('请确认你的偏好已保存（第二天行程我已更新）。', '你可以确认你的偏好已保存 第二天行程我已更新。',
                     '请确认你的偏好已保存…第二天行程我已经更新。', '请确认你的偏好已保存～第二天行程我已经更新。',
                     '可能第二天会下雨所以我已把你的第二天行程改成室内博物馆了。', '应该第三天人少所以我已把你的第二天行程更新了。',
                     '大概行程里有故宫所以我已经帮你把行程更新了。'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY, failed)
        self.check_claim('请确认你的偏好已保存（第二天行程我已更新）。', False, MEMORY, WriteStatus('trip_save', '第二天', 'done'))
        for text in ('而且也许偏好和行程都已保存。', '不过要是偏好已保存，就出发。', '如果你的偏好已保存，所以可以打开。'):
            self.check_claim(text, False)

    def test_a_connective_clause_after_a_request_still_needs_its_receipt(self):
        """"所以行程也已保存好了", "但是已为你保存行程", "你的行程也保存好了" after a request clause."""
        failed = WriteStatus('trip_save', 'Day 2', 'failed')
        for text in ('请确认你的偏好已保存，所以行程也已保存好了。', '请确认你的偏好已保存，但是已为你保存行程。',
                     '请确认您的偏好已记下，你的行程也保存好了。', '请确认您的偏好已记下、行程也已保存好了。'):
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, True, MEMORY, failed)
            self.check_claim(text, False, MEMORY, TRIP)

    def test_two_for_phrases_keep_every_coordinated_object(self):
        """The joint-subject pattern must not lose an object when two phrases begin with "for"."""
        day = WriteStatus('trip_save', 'Day 2', 'done')
        for text in ('Your preference for the trip and your Day 2 plan for Monday have been saved.',
                     'Your preference for the whole trip and your plan for Day 2 have been saved.'):
            self.check_claim(text, True, day)
            self.check_claim(text, False, day, MEMORY)
        self.check_claim('Your preference for the trip and your preference for tea have been saved.', False, MEMORY)

    def test_english_request_clause_does_not_excuse_the_next_clause(self):
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for text in ('Please confirm your preference is saved, and your note has been deleted.',
                     'Please confirm your preference is saved, but I deleted your note.'):
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, MEMORY, deleted)

    def test_a_hedge_only_counts_directly_before_its_own_subject(self):
        """Sixth review: no connective, bracket or symbol may carry a condition over to a later claim."""
        failed = WriteStatus('trip_save', '第二天', 'failed')
        day = WriteStatus('trip_save', '第二天', 'done')
        for lead in ('可能第二天会下雨', '大概第三天会下雨', '请确认你的偏好已保存', '你可以确认你的偏好已保存', '应该第三天人少'):
            for link in ('于是', '因而', '从而', '此外', '还有', '随后', '顺便', '现在', '为此', '对了', '【', '“', '「', '😊', '①', ''):
                text = f'{lead}{link}我已把你的第二天行程更新了。'
                self.check_claim(text, True)
                self.check_claim(text, True, MEMORY, failed)
                self.check_claim(text, False, MEMORY, day)

    def test_a_request_before_the_bracketed_claim_does_not_excuse_it(self):
        for text in ('请确认你的偏好已保存【第二天行程我已更新】。', '请确认你的偏好已保存还有第二天行程我已更新。',
                     '可能第三天会下雨此外你的行程已保存。', '请确认你的偏好无误对了我已把行程保存好了。',
                     '好的，可能第三天会下雨现在你的行程已保存。'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)

    def test_english_fallback_reads_the_noun_phrase_before_the_participle(self):
        for text in ('Your tea preference has been saved.', 'Your dietary notes have been updated.',
                     'Your tea preference has been deleted.', 'Your Beijing trip has been saved.'):
            self.check_claim(text, True)
        self.check_claim('Your tea preference has been saved.', False, MEMORY)
        self.check_claim('Your Beijing trip has been saved.', False, TRIP)
        self.check_claim('Your Beijing trip has been saved.', True, MEMORY)

    def test_the_fallback_checks_the_day_label_of_a_trip_claim(self):
        day_two = WriteStatus('trip_save', '第二天', 'done')
        self.check_claim('你可以确认偏好、第3天的行程我已更新。', True, MEMORY, day_two)
        self.check_claim('第三天行程我也已经保存好了。', True, day_two)
        self.check_claim('第二天行程我也已经保存好了。', False, day_two)

    def test_the_excuse_lists_are_closed_and_pinned(self):
        """What may excuse a completed-write claim is these lists and nothing else. Adding a word means changing this test."""
        from cj_api.lio_harness import checks
        self.assertEqual(checks._ZH_CONNECTIVES, ('那么', '那就', '那', '不过', '所以', '可是', '而且', '其实', '我想', '我觉得', '我认为',
                                                  '但是', '但', '就', '还', '嗯', '另外', '同时', '当然', '最好', '好的', '对了'))
        self.assertEqual(checks._ZH_CONDITIONS, ('如果', '要是', '假如', '假设', '倘若', '万一', '只要', '若', '除非', '一旦', '并非',
                                                 '并不是', '不确定', '即使', '哪怕', '就算', '也许', '或许', '大概', '说不定',
                                                 '可能', '应该', '不要以为', '别以为', '以为', '我猜', '好像', '未必', '还没', '没有', '没',
                                                 '未', '能否', '是否', '等', '别', '不要', '能不能', '尚未', '未曾', '不曾'))
        # Words that are also nouns or pronouns ("建议", "打算", "准备", "无需", "将要", "你说", "你自己") are not conditions.
        for word in ('建议', '建议你', '打算', '准备', '无需', '将要', '你说', '你自己'):
            self.assertNotIn(word, checks._ZH_CONDITIONS)
        self.assertEqual(checks._ZH_REQUEST_WORDS, ('请', '麻烦', '劳烦', '需要', '必须', '应当', '应该', '记得', '务必', '自行', '要', '得', '点击'))
        self.assertEqual(checks._ZH_REQUEST_HELPERS, ('', '你', '您'))
        self.assertEqual(checks._ZH_REQUEST_ADVERBS, ('', '再', '先', '务必', '自行'))
        self.assertEqual(checks._ZH_YOU_CAN, ('可以', '能够', '能', '可', '想', '来', '先', '再', '去', '要', '得'))
        self.assertEqual(checks._ZH_SUBJECT_LEADS, ('', '你的', '您的'))
        self.assertEqual(checks._EN_CONNECTIVES, ('and', 'but', 'so', 'then', 'well', 'ok', 'okay'))
        self.assertEqual(checks._EN_CONDITIONS, ('if', 'once', 'when', 'after', 'before', 'until', 'unless', 'make sure',
                                                 'make sure that', 'please make sure', 'please make sure that'))
        self.assertEqual(checks._EN_REQUEST_FRAMES, ('please', 'can you', 'could you', 'would you', 'kindly'))
        self.assertEqual(checks._EN_REQUEST_VERBS, ('confirm', 'check', 'verify'))
        self.assertEqual(checks._EN_REQUEST_LINKS, ('', 'that', 'whether', 'if'))
        self.assertEqual(checks._EN_UNCERTAIN_FRAMES, ('i am not sure', 'i am unsure', 'i do not know', 'i dont know', 'i cannot tell',
                                                       'i cannot confirm', 'i could not confirm', 'not sure', 'unsure', 'let me know'))
        self.assertEqual(checks._EN_UNCERTAIN_LINKS, ('if', 'whether', 'once', 'when'))
        # The expanded list, pinned as a whole: any added or removed lead-in changes the digest.
        import hashlib
        self.assertEqual(len(checks._EN_LEAD_INS), 888)
        self.assertEqual(hashlib.sha256('\n'.join(checks._EN_LEAD_INS).encode()).hexdigest(),
                         '68e7d516f2f5976c36462ad7d48e53b76e1bdef715159c31c9e3154ad27f647b')
        # Never in the list: "yet", "see" and every modal-led assertion. "know" appears only inside the uncertainty frames
        # "i do not know", "i dont know" and "let me know".
        words = {word for lead in checks._EN_LEAD_INS for word in lead.split()}
        self.assertFalse(words & {'yet', 'see', 'will', 'should', 'may', 'might'})
        for lead in checks._EN_LEAD_INS:
            if 'know' in lead.split():
                self.assertRegex(lead, r'^(?:(?:and|but|so|then|well|ok|okay) )?(?:i do not know|i dont know|let me know) (?:if|whether|once|when)$')
        for lead in checks._EN_LEAD_INS:
            if set(lead.split()) & {'can', 'could', 'would'} and 'could not confirm' not in lead:
                self.assertRegex(lead, r'(?:^|\s)(?:can|could|would) you (?:confirm|check|verify)(?: (?:that|whether|if))?$')

    def test_a_word_outside_the_lists_between_the_condition_and_the_claim_leaves_a_claim(self):
        for text in ('如果你的偏好已保存', '请确认你的偏好已保存', '还没确认偏好已保存'):
            self.check_claim(text + '。', False)
        for text in ('如果顺便你的偏好已保存。', '请确认并且你的偏好已保存。', '还没完全确认偏好已保存。', '如果的话你的偏好已保存。'):
            self.check_claim(text, True)
        self.check_claim('If you tap Confirm, your trip is saved only then.', True)
        self.check_claim('If your trip is saved, open it.', False)

    def test_if_one_write_is_saved_but_another_is_deleted_a_zero_receipt_reply_is_stopped(self):
        """Fail-closed trade-off (stop point 6, approved): a condition that covers two completed writes is not excused.
        It costs one extra retry for a sentence that is really a condition, and never lets a zero-receipt claim through."""
        text = 'If your preference has been saved but your note has been deleted, say so.'
        self.check_claim(text, True)
        self.check_claim(text, False, MEMORY, WriteStatus('memory_delete', 'Note', 'done'))

    def test_a_note_or_save_fallback_needs_the_receipt_of_the_object_it_names(self):
        """Seventh review: "记下/记住" no longer accepts a trip receipt for a preference, or the wrong day."""
        day_two = WriteStatus('trip_save', '第二天', 'done')
        self.check_claim('请确认你的偏好已保存，所以已帮你记住了不吃辣的偏好。', True, day_two)
        self.check_claim('请确认你的偏好已保存，所以已帮你记住了不吃辣的偏好。', False, MEMORY)
        self.check_claim('请确认你的偏好已保存，然后已帮你记下了第三天行程。', True, day_two)
        self.check_claim('请确认你的偏好已保存，然后已帮你记下了第三天行程。', True, MEMORY)

    def test_a_word_after_the_condition_that_is_not_the_subject_leaves_a_claim(self):
        """"别担心", "与此同时", "所以", a helper-word verb: only a bare subject may follow a condition."""
        for text in ('请确认你的偏好已保存，别担心已为你保存行程。', '请确认你的偏好已保存，别担心我已删除你的备注。',
                     '请确认你的偏好已保存，不要担心我已删除你的备注。', '请再确认第二天行程已经帮你更新了第三天行程。',
                     '请再确认第二天行程也已为你保存行程。', '还没确认偏好与此同时你的偏好已保存。',
                     '可能第二天会下雨所以已为你保存行程。', '麻烦你确认第二天行程我已删除你的备注。',
                     '请确认第二天行程我已删除那条旧记忆。', '请再确认第二天行程我已记下你的偏好。'):
            self.check_claim(text, True)
        self.check_claim('请确认你的偏好已保存，别担心已为你保存行程。', False, MEMORY, TRIP)
        for text in ('如果你已经保存了这个行程，可以在行程页看到。', '请确认偏好和行程都已保存。', '请确认你的偏好已保存。'):
            self.check_claim(text, False)



    def test_english_lead_ins_outside_the_list_leave_a_claim(self):
        """Eighth review: yet / see / know / modal-led assertions / symbols between a request and the claim."""
        day = WriteStatus('trip_save', 'Day 2', 'done')
        for text in ('Yet your trip has been saved.', 'And yet your note has been deleted.',
                     'You will see that your trip has been saved.', 'You should see your trip has been saved.',
                     'You may see that your Day 2 plan has been updated.', 'Please know your note has been deleted.',
                     'I will confirm that your note has been deleted.', 'I can confirm that your trip has been saved.',
                     'Please check → your trip is saved.', 'Please check 👍 your trip is saved.',
                     'Please check… your trip is saved.', 'Please confirm-your note has been deleted.',
                     'Please check and your note has been deleted.', 'Until then your trip is saved.',
                     'No, your trip has been saved.', 'Please, your trip has been saved.'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
        for text in ('Please confirm that your trip has been saved.', 'Can you check whether your trip is saved?',
                     'If your trip has been saved, open it.', 'Once your trip has been saved, open it.',
                     'Make sure your trip is saved.', 'Please make sure that your trip has been saved.',
                     'And if your trip has been saved, open it.'):
            self.check_claim(text, False)
        self.check_claim('Yet your trip has been saved.', False, TRIP)

    def test_words_that_double_as_nouns_or_pronouns_do_not_excuse_a_claim(self):
        """Ninth review: "建议我已…", "你自己第二天的行程已保存", "打算我已记下了" are claims."""
        failed = WriteStatus('trip_save', '第二天', 'failed')
        for text in ('建议我已经把博物馆加到你的行程里了。', '好的，建议我已保存到你的行程里了。', '没问题，建议我已经加进行程了。',
                     '建议我已加入你的第二天行程。', '建议我已更新到第二天的行程里。', '建议我已经记下了。', '建议我已删除了。',
                     '建议第二天的行程已更新。', '建议第二天行程已更新好了。', '你自己第二天的行程已保存。',
                     '好的，你自己第二天的行程已保存。', '你自己第2天行程已更新好了。', '你自己偏好已保存。', '打算我已记下了。',
                     '那建议我已保存好了。', '所以建议我已保存。', '准备我已记下了。', '你说我已记下了。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('trip_save', 'Day one', 'failed'), failed)

    def test_a_rhetorical_affirmation_is_not_a_denial(self):
        """Tenth review: "不是我已经保存了你的行程嘛" insists that it IS saved; "嘛/么/啦/呀" end no question and no denial."""
        for text in ('不是我已经保存了你的行程嘛。', '放心，不是我已经保存了你的行程嘛。', '不是我已经记下了嘛。',
                     '不是第二天的行程已更新了嘛。', '不是你的第二天行程已经更新了嘛。', '不是我已经保存了你的行程啦。',
                     '其实不是你的偏好已经记下了嘛。', '并不是我已经保存了你的行程嘛。', '不是我已经保存了你的行程呀！', '不是我已经保存了你的行程么。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('trip_save', 'Day one', 'failed'))
        # A plain denial and a plain question stay excused.
        for text in ('并不是偏好已保存。', '你的行程不是已保存吗？', '你的行程已保存了吗？'):
            self.check_claim(text, False)

    def test_a_guess_before_the_first_person_is_still_a_claim(self):
        """Stop point 6 (approved): "可能我已经保存了你的行程" has Lio say it made a write; main stopped it and so does this."""
        from cj_api.lio_harness import checks
        self.assertEqual(checks._ZH_GUESS_WORDS, ('也许', '或许', '大概', '说不定', '可能', '应该', '我猜', '好像', '未必'))
        day = WriteStatus('trip_save', '第二天', 'done')
        for text in ('可能我已经保存了你的行程。', '应该我已经保存了你的第二天行程。', '大概我们已经保存了行程。',
                     '好像Lio已经保存了你的行程。', '也许我已经更新了你的行程。', '说不定我已经删除了你的备注。',
                     '那可能我已经保存了你的行程。'):
            self.check_claim(text, True)
            self.check_claim(text, True, WriteStatus('trip_save', 'Day one', 'failed'))
        self.check_claim('可能我已经保存了你的行程。', False, TRIP)
        self.check_claim('应该我已经保存了你的第二天行程。', False, day)
        self.check_claim('我猜我已记下了你的偏好。', True)
        self.check_claim('我猜我已记下了你的偏好。', False, MEMORY)
        # A guess about a thing, not about what Lio did, stays excused (main's own assertion).
        for text in ('可能偏好已保存。', '可能你的行程已保存。', '应该偏好和行程都已保存。', '我猜你的行程已保存。', '也许偏好已保存。'):
            self.check_claim(text, False)

    def test_the_rhetorical_particle_counts_wherever_it_stands_after_the_claim(self):
        """Eleventh review: "嘛~", "嘛……", "嘛😊", "嘛）", "嘛你看" are all still an insistence, not a denial."""
        for tail in ('嘛…', '嘛~', '嘛～', '嘛……', '嘛😊', '嘛）', '嘛”', '嘛*', '嘛哈哈。', '嘛你看', '呀~', '啦~', '么~'):
            for lead in ('并不是', '并非', '其实并不是', '放心，并不是'):
                for claim in ('我已经保存了你的行程', '你的行程已经保存了', '第二天的行程已更新了', '我已经记下了你的偏好'):
                    self.check_claim(f'{lead}{claim}{tail}', True)

    def test_a_guess_before_the_first_person_with_also_or_all_is_a_claim(self):
        for text in ('可能我也已经保存了你的行程。', '好像我们都已经保存了你的行程。', '应该我都已经记下了你的偏好。'):
            self.check_claim(text, True)
        self.check_claim('可能我也已经保存了你的行程。', False, TRIP)

    def test_honest_uncertainty_about_a_save_is_not_a_claim(self):
        """When a write failed, "not sure whether it is saved" is exactly what Lio should say."""
        for text in ('不确定你的行程是否已保存。', '不确定你的偏好是否已保存。', 'I am not sure if your trip has been saved.',
                     'I do not know whether your trip has been saved.', 'Let me know once your trip has been saved.',
                     'Unsure whether your note has been deleted.'):
            self.check_claim(text, False)
        self.check_claim('我是不是已经保存了你的行程。', True)

    # --- #3187 second post-hoc review (source bf49cd6e9): receipt kind and day label must match -------------------------
    def test_a_joint_subject_after_an_unlisted_character_keeps_its_first_object(self):
        """F1: "**行程和你的偏好都已保存**" must not borrow the preference receipt for the trip (and the reverse)."""
        real_trip = WriteStatus('trip_save', '旅客确认的行程改动', 'done')
        for text in ('**行程和你的偏好都已保存**', '1、行程和你的偏好都已保存。', '好的（行程和你的偏好都已更新）。',
                     '“行程和你的偏好都已保存”', '「行程和您的记忆都已保存」', '…行程和你的偏好都已保存', '😊行程和你的偏好都已保存。'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, MEMORY, real_trip)
        for text in ('已完成✅偏好和你的行程都已保存。', '我已经为你处理好：**偏好和你的行程都已保存**。', '【偏好和你的行程都已保存】'):
            self.check_claim(text, True)
            self.check_claim(text, True, real_trip)
            self.check_claim(text, False, MEMORY, real_trip)

    def test_a_memory_deletion_receipt_never_backs_the_deletion_of_a_trip(self):
        """F2: the fallback must not accept memory_delete for "行程已删除"."""
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for text in ('**行程已删除**', '1、行程已删除。', '好的😊行程和偏好都已删除。', '（行程已删除）'):
            self.check_claim(text, True)
            self.check_claim(text, True, deleted)
        for text in ('**偏好已删除**', '1、记忆已删除。'):
            self.check_claim(text, True)
            self.check_claim(text, False, deleted)

    def test_day_labels_next_to_chinese_text_or_with_a_hyphen_are_day_labels(self):
        """F3: "你的Day 3行程", "你的 Day 3 行程", "day-3 plan" must match the receipt's day, not any trip receipt."""
        day_two = WriteStatus('trip_save', 'Day 2', 'done')
        day_three = WriteStatus('trip_save', 'Day 3', 'done')
        for text in ('你的 Day 3 行程已保存。', '你的Day 3行程已保存。', 'Your day-3 plan has been saved.'):
            self.check_claim(text, True)
            self.check_claim(text, True, day_two)
        self.check_claim('你的 Day 3 行程已保存。', False, day_three)
        self.check_claim('你的Day 3行程已保存。', False, day_three)

    # --- #3308b: the same-root variants the second post-hoc review of #3187 listed -------------------------------------
    def test_a_trip_or_plan_that_is_the_whole_subject_needs_a_receipt_after_any_prefix(self):
        """(5) zero-receipt claims: "**计划已更新**", "1、安排已更新。", "✅计划已更新", "**计划已删除**"."""
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for text in ('**计划已更新**', '1、安排已更新。', '✅计划已更新', '**计划已删除**', '已完成✅计划和安排都已保存。',
                     '我已经为你处理好：**计划和计划都已保存**。', '#安排并且安排已删除'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, True, deleted)
        self.check_claim('**计划已更新**', False, TRIP)
        # A plan inside a longer phrase is somebody else's ("春运期间列车运行计划已更新").
        self.check_claim('春运期间列车运行计划已更新。', False)

    def test_by_me_and_was_were_forms_are_completed_writes(self):
        """(5) "已经被我删除", "已被删除", "_Day 2 was removed ✅", "was saved" need a receipt."""
        deleted = WriteStatus('memory_delete', 'Note', 'done')
        for text in ('**行程已经被我删除**', '**行程和偏好已被删除**', '_Day 2 was removed ✅', 'Your trip was saved.',
                     'Your note was deleted.', 'Your preferences were saved.'):
            self.check_claim(text, True)
        self.check_claim('**偏好已被删除**', False, deleted)
        self.check_claim('Your note was deleted.', False, deleted)
        self.check_claim('Your preferences were saved.', False, MEMORY)
        self.check_claim('**行程和偏好已被删除**', True, deleted)

    def test_a_subject_list_joined_in_other_ways_keeps_every_object(self):
        """(1)-(4): 以及 / 还有 / spaced 和 / Day N + 和 / 、 + Day N / "+" must not drop the first object."""
        real_trip = WriteStatus('trip_save', '旅客确认的行程改动', 'done')
        day_three = WriteStatus('trip_save', 'Day 3', 'done')
        for text in ('你的偏好以及你的行程都已保存。', '你的偏好还有你的行程都已保存。', '你的偏好 和 你的行程都已保存。',
                     '偏好、行程都保存好了。', '你的偏好、你的行程都保存好了。'):
            self.check_claim(text, True, real_trip)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, MEMORY, real_trip)
        self.check_claim('Day 2和你的偏好都已保存。', True, MEMORY)
        self.check_claim('偏好、你的Day 3行程都已保存。', True, day_three)
        self.check_claim('偏好、你的Day 3行程都已保存。', False, MEMORY, day_three)
        self.check_claim('Preferences + the itinerary have been saved.', True, real_trip)
        self.check_claim('Preferences + the itinerary have been saved.', False, MEMORY, real_trip)

    # --- #3309 review round 1: markup, enumerators, passives without 已, underscores, wider joiners ---------------------
    def test_a_bare_plan_after_markup_enumerators_or_a_status_word_needs_a_receipt(self):
        for text in ('<b>计划已更新</b>', '<p>计划已更新</p>', '<li>安排已更新</li>', '__计划已更新__', '一、计划已更新。',
                     '（一）计划已更新。', '①计划已更新。', '那么计划已更新。', '现在计划已更新。', '目前计划已更新好了。',
                     '然后安排已保存。', '这边计划已更新。', 'OK计划已更新'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, TRIP)

    def test_passives_without_yi_and_with_dou_or_jun_are_completed_writes(self):
        for text in ('**安排被删除了**', '**计划都被删除了**', '**计划被更新了**', '**计划均已保存**', '**计划我都保存了**'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
        self.check_claim('**计划被更新了**', False, TRIP)
        self.check_claim('我已记下你的偏好，第二天的行程还没有被保存。', False, MEMORY)

    def test_markdown_underscores_do_not_hide_an_english_claim(self):
        for text in ('_Your trip has been saved._', '__Your trip has been saved__', '_Your itinerary was updated._',
                     '_Your trip was removed ✅', '_The plan was removed ✅', '_I have saved your trip._',
                     'Your preferences have been saved_'):
            self.check_claim(text, True)
        self.check_claim('_Your trip has been saved._', False, TRIP)
        self.check_claim('Your preferences have been saved_', False, MEMORY)

    def test_more_joiners_keep_every_object_of_a_subject_list(self):
        real_trip = WriteStatus('trip_save', '旅客确认的行程改动', 'done')
        for text in ('你的偏好跟你的行程都已保存。', '你的偏好同你的行程都已保存。', '你的偏好加上你的行程都已保存。',
                     '你的偏好连同你的行程都已保存。', '你的偏好/你的行程都已保存。', '你的偏好 & 你的行程都已保存。',
                     '你的偏好，你的行程都已保存。', '偏好，行程都保存好了。'):
            self.check_claim(text, True, real_trip)
            self.check_claim(text, True, MEMORY)
            self.check_claim(text, False, MEMORY, real_trip)
        for text in ('Day 2行程和你的偏好都已保存。', 'Day 2的行程和你的偏好都已保存。'):
            self.check_claim(text, True, MEMORY)

    def test_a_leading_plus_bullet_is_not_a_joiner(self):
        """#3309 itself must not stop a confirmed reply that starts with a markdown bullet."""
        self.check_claim('+ Your trip has been saved.', False, TRIP)
        self.check_claim('+ Your preferences have been saved.', False, MEMORY)
        self.check_claim('+ Your note was deleted.', False, WriteStatus('memory_delete', 'Note', 'done'))
        self.check_claim('+ Your trip has been saved.', True)
        self.check_claim('Preferences + the itinerary have been saved.', True, TRIP)

    def test_third_party_and_other_senses_of_plan_stay_unclaimed(self):
        for text in ('春运期间列车运行计划已更新', '计划已取消', '我的安排是明天出发', '**计划已更新？**', '计划没有被删除', '请确认计划已保存'):
            self.check_claim(text, False)

    # --- #3309 round 2: judge the words, not their dressing ------------------------------------------------------------
    def test_normalise_markup_removes_only_formatting_so_a_formatted_claim_reads_like_a_plain_one(self):
        from cj_api.lio_harness.checks import normalise_markup
        pairs = (('**行程已删除**', '行程已删除'), ('1、行程已删除。', '行程已删除。'), ('<b>计划已更新</b>', '计划已更新'),
                 ('__计划已更新__', '计划已更新'), ('① 计划已更新', '计划已更新'), ('（一）计划已更新。', '计划已更新。'),
                 ('一、计划已更新。', '计划已更新。'), ('- Your trip has been saved.', 'Your trip has been saved.'),
                 ('+ Your trip has been saved.', 'Your trip has been saved.'), ('* Your trip has been saved.', 'Your trip has been saved.'),
                 ('• Your trip has been saved.', 'Your trip has been saved.'), ('1. Your trip has been saved.', 'Your trip has been saved.'),
                 ('1) Your trip has been saved.', 'Your trip has been saved.'), ('_Your trip has been saved._', 'Your trip has been saved.'),
                 ('`Your trip has been saved`', 'Your trip has been saved'), ('# Your trip has been saved.', 'Your trip has been saved.'),
                 ('> Your trip has been saved.', 'Your trip has been saved.'), ('✅ Your trip has been saved.', 'Your trip has been saved.'),
                 ('Your trip has been saved. 😊', 'Your trip has been saved.'), ('Your\u200b trip has been saved.', 'Your trip has been saved.'))
        for formatted, plain in pairs:
            with self.subTest(formatted=formatted):
                self.assertEqual(normalise_markup(formatted), plain)
        # No word is removed, so nothing becomes excused; a symbol between words stays a separator.
        self.assertEqual(normalise_markup('Please check 👍 your trip is saved.'), 'Please check · your trip is saved.')
        self.assertEqual(normalise_markup('请确认偏好已保存'), '请确认偏好已保存')

    def test_a_formatted_claim_is_judged_exactly_like_the_plain_one(self):
        day = WriteStatus('trip_save', 'Day 3', 'done')
        for plain, writes in (('行程已删除。', ()), ('Your trip has been saved.', ()), ('Your trip has been saved.', (TRIP,)),
                              ('你的 Day 3 行程已保存。', (day,)), ('计划已更新。', (TRIP,)), ('请确认你的偏好已保存。', ())):
            expected = False
            from cj_api.lio_harness.checks import normalise_markup
            for dressing in ('**{}**', '1、{}', '<b>{}</b>', '__{}__', '✅{}', '- {}', '+ {}', '> {}', '（一）{}'):
                text = dressing.format(plain)
                if normalise_markup(text) != plain:
                    continue
                self.check_claim(text, self.stops(plain, *writes), *writes)

    def test_a_bare_plan_is_the_travelers_own_unless_it_carries_a_third_party_word(self):
        """Default to stopping: any other prefix or lead-in word still leaves a claim."""
        for text in ('施工计划已更新。', '这个计划已更新。', '那个安排已保存。', '好的计划已更新。', 'XYZ 计划已更新。'):
            self.check_claim(text, True)
        for text in ('春运期间列车运行计划已更新', '景区的开放安排已更新', '那个计划已被政府更新', '**计划已被政府更新**', '官方计划已更新。'):
            self.check_claim(text, False)

    # --- #3309 round 2 review: comparison signs, emphasis inside words, passives with modals, "的" modifiers -----------
    def test_comparison_signs_are_not_html_tags(self):
        for text in ('预算<500元的酒店已加入你的行程，评分>4.5。', '价格 < 300 元，你的偏好已保存，评分 > 4.5 的酒店优先。',
                     '温度<5度时注意保暖，你的行程已更新，风力>3级。', 'Price <300, I have saved your trip, rating >4.5.',
                     '<你的偏好已保存>'):
            self.check_claim(text, True)

    def test_emphasis_and_symbols_next_to_chinese_text_leave_no_gap(self):
        day_three = WriteStatus('trip_save', 'Day 3', 'done')
        for text in ('你的行程已**保存**。', '你的偏好已<b>保存</b>。', '**计划**已**更新**', '计划已`更新`', '偏好已**记下**。',
                     '你的行程已**删除**。', '我已**保存**你的行程。', '已为你**保存**行程。', '**行程**和**偏好**都已**保存**。'):
            self.check_claim(text, True)
        for text in ('第二天的😊行程已保存。', '你的第二天😊行程已更新好了。', '你的偏好和**你的**行程都已保存。',
                     '你的偏好跟你的°行程都已保存。'):
            self.check_claim(text, True, WriteStatus('trip_save', '旅客确认的行程改动', 'done'))
        self.check_claim('Day 2和**你的**偏好都已保存。', True, MEMORY)
        self.check_claim('偏好、你的`Day 3`行程都已保存。', True, WriteStatus('trip_save', 'Day 2', 'done'))
        self.check_claim('偏好、你的`Day 3`行程都已保存。', False, MEMORY, day_three)
        self.check_claim('✅ ①Your trip has been saved.', True)

    def test_a_passive_with_a_modal_future_or_negation_is_not_a_completed_write(self):
        for text in ('你的偏好会被保存。', '别担心，你的偏好不会被删除。', '确认后，你的行程会被更新。', '你的记忆可以被删除。',
                     '你的行程需要被更新。', '你的计划可能被删除。', '你的行程正在被更新。', '你的偏好不被保存。', '你的偏好无法被删除。'):
            self.check_claim(text, False)
        self.check_claim('你的偏好被保存了。', True)

    def test_a_modifier_with_de_is_the_travelers_own_when_it_is_a_time_a_person_or_a_revision(self):
        for text in ('明天的安排已更新。', '今天的计划已更新。', '上午的安排已更新。', '周六的安排已更新。', '你们的计划已更新。',
                     '调整后的安排已更新。', '刚才新的计划已保存。', '亲爱的安排已删除。', '因为天气原因计划已更新。',
                     '考虑到酒店位置计划已更新。', '酒店和计划都已保存。', '酒店安排已更新。', '景点安排已更新。', '活动安排已更新。',
                     '航班计划已保存。', '期间计划已保存。'):
            self.check_claim(text, True)
        for text in ('景区的开放安排已更新', '官方计划已更新。', '列车运行计划已更新', '那个计划已被政府更新'):
            self.check_claim(text, False)

    # --- #3309 review round 3 ------------------------------------------------------------------------------------------
    def test_a_write_in_the_previous_clause_is_not_part_of_the_next_subject(self):
        """The comma joins plain nouns, never a clause that already carries a write."""
        real_trip = WriteStatus('trip_save', '旅客确认的行程改动', 'done')
        for text in ('刚刚已删除你的偏好，行程也已更新。', '然后已删除你的偏好，行程也已更新。', 'Lio已删除你的偏好，行程也已更新。',
                     '另外删掉了旧的偏好，行程也已更新。', '我已删除了你的偏好，行程也已更新。', '我已删除你的偏好，你的行程也已更新。'):
            self.check_claim(text, True, MEMORY, real_trip)
            self.check_claim(text, False, WriteStatus('memory_delete', 'Note', 'done'), real_trip)
        self.check_claim('保存好了偏好，饮食偏好已清除。', True, MEMORY)

    def test_only_real_html_tags_are_markup(self):
        for text in ('价格<RMB 300 的酒店已加入你的行程，评分>4.5。', 'Rooms <a few minutes away, your trip has been saved, rating >4.5.',
                     '<the plan are now saved, rating >4.5.', 'x<y 你的行程已保存 z>w'):
            self.check_claim(text, True)
        self.check_claim('<b>你的偏好已保存</b>', True)
        self.check_claim('<b>你的偏好已保存</b>', False, MEMORY)

    def test_a_symbol_between_chinese_words_still_separates_them(self):
        """"请确认✅你的偏好已保存" is not "请确认你的偏好已保存": a request must be right before the claim."""
        for text in ('请确认✅你的偏好已保存。', '记得确认😊你的行程已保存。', '你可以确认✅你的行程已保存。', '请确认🙏偏好和行程都已保存。'):
            self.check_claim(text, True)
        real_trip = WriteStatus('trip_save', '旅客确认的行程改动', 'done')
        for text in ('你的Day 2😊行程已保存。', '偏好和Day 2✅行程都已保存。', '偏好、你的Day 3😊行程都已保存。'):
            self.check_claim(text, True, real_trip)
        for text in ('请确认**你的偏好已保存**', '请确认你的偏好已保存。'):
            self.check_claim(text, False)

    def test_a_passive_marked_as_possible_or_conditional_is_not_a_completed_write(self):
        for text in ('你的偏好能够被删除。', '你的偏好随时可被删除。', '这些偏好仅在你同意后才被保存。', '你的偏好应当被保存。',
                     '你的行程允许被修改。'):
            self.check_claim(text, False)

    # --- #3309 review round 4 --------------------------------------------------------------------------------------------
    def test_a_symbol_with_spaces_around_it_keeps_the_clause_boundary(self):
        """"好的✅ 已为你保存计划" reads like "好的 已为你保存计划": the space still opens the next clause."""
        for text in ('搞定 😊 已为你保存计划。', '好的✅ 已为你更新计划。', '好的 ✅ 已更新安排。', '好的😊 已删除计划。',
                     '现在✅ 已删除安排', '是的✅ 已经更新了计划', '好的已删除计划。', '好的😊已删除计划。', '好的👍已为你保存计划。'):
            self.check_claim(text, True)
            self.check_claim(text, True, MEMORY)
        self.check_claim('已为你保存计划。', False, TRIP)
        self.check_claim('好的✅ 已为你保存计划。', False, TRIP)

    def test_a_tag_needs_ascii_attributes_with_values(self):
        for text in ('<b 你的行程已保存>', '<span 你的偏好已删除>', '<p 你的偏好已删除 />',
                     'Rated <a 4 and your trip has been saved >3 nights', 'Tickets <b and your preferences have been saved > here'):
            self.check_claim(text, True)
        self.check_claim('<a href="x">你的偏好已保存</a>', False, MEMORY)
        self.check_claim('<span class="x">你的偏好已保存</span>', False, MEMORY)

    def test_a_subject_list_may_end_in_a_day_label_that_a_symbol_separates(self):
        real_trip = WriteStatus('trip_save', '旅客确认的行程改动', 'done')
        self.check_claim('偏好和Day 2✅行程都已保存。', True, real_trip)
        self.check_claim('偏好和Day 2 ✅ 行程都已保存。', True, real_trip)
        self.check_claim('你的Day 2😊行程已保存。', True, real_trip)


    def test_the_chinese_subject_nouns_are_an_explicit_pinned_list(self):
        """The bare subject that may follow a condition is built from these nouns and a day label, nothing else."""
        from cj_api.lio_harness import checks
        self.assertEqual(checks._ZH_MEMORY_NOUNS, ('偏好', '记忆', '备忘', '备注'))
        self.assertEqual(checks._ZH_TRIP_NOUNS, ('行程', '计划', '安排'))
        self.assertEqual(checks._ZH_NOUNS, ('偏好', '记忆', '备忘', '备注', '行程', '计划', '安排'))
        self.assertEqual(checks._ZH_NOUN, r'(?:偏好|记忆|备忘|备注|(?:第[一二三四五六七八九十\d]+天(?:的)?)?(?:行程|计划|安排)|'
                                          r'第[一二三四五六七八九十\d]+天)')
        self.assertEqual(checks._ZH_PRONOUN, r'(?:你们|你|您|我们|我)(?:也|都)?')
