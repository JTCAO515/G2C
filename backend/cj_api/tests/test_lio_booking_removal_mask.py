"""#2643: a booking target cannot override the origin or reply evidence."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from cj_api import lio_memory_mask as mask
from test_lio_memory_mask_account import A, B, AccountDb, Message, at, binding, given, refs, seen
from test_lio_removal_mentions import turn


class MissingCurrent(AccountDb):
    def _rows(self, sql, params):
        rows = super()._rows(sql, params)
        if 'UNION ALL SELECT NULL::jsonb' in sql:
            self_scope, check_scope = params
            assert self_scope == check_scope == A
            return [*rows, (None,)]
        return rows


def _check_booking_audit(lines):
    # A completed legacy answer can hide a failure after the new chain assembled its context.
    for line in lines:
        assert 'UNKNOWN' not in line and 'REJECTED' not in line and 'outcome=error:' not in line, line


class BookingMask(TestCase):
    def test_booking_audit_allows_normal_handoff_but_rejects_failures(self):
        handoff = 'LIO_HARNESS_TURN outcome=declined:legacy_intent intent=trip_plan'
        _check_booking_audit([handoff])
        for failure in ('M4_MODEL_UNKNOWN', 'LIO_INTAKE_REJECTED', 'LIO_HARNESS_TURN outcome=error:RuntimeError'):
            with self.subTest(failure=failure), self.assertRaises(AssertionError):
                _check_booking_audit([failure, handoff])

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

    def test_missing_current_source_preserves_the_original_mask_and_quotes(self):
        rows = [turn(1, 'I prefer boutique hotels.'), turn(2, 'Remove my booking at the quiet hotel.'),
                turn(3, 'Where?'), turn(4, 'Next?')]
        for status in ('disabled', 'withdrawn'):
            db = MissingCurrent(rows, items={(A, 'hotel'): status}, origins=[(A, 'hotel', rows[:1])],
                                records={(A, 'm2'): [seen()], (A, 'm3'): [seen('m2')],
                                         (A, 'm4'): [seen(replies=['m3'])]})
            result = mask.read_mask(db, binding(), refs(*rows), timeline=True)
            self.assertEqual(result.masked, {'m1', 'm2'})
            self.assertEqual(result.withheld, {'m1', 'm2', 'm3', 'm4'})

    def test_manual_stop_cannot_borrow_another_items_origin_or_lose_quotes_at_the_cap(self):
        for removal in ('Please remove my quiet hotel preference.', '请删除我喜欢安静的酒店的记忆。',
                        'Please remove my reservation at the quiet hotel.', '请取消我在安静的酒店的预订。'):
            rows = [turn(1, 'I prefer slow-paced trips.'), turn(2, removal), turn(3, 'Next?'),
                    turn(4, 'Tomorrow?'), turn(5, 'Fare?')]
            records = {(A, row.mid): [given(), context] for row, context in zip(
                rows, [seen(), seen(), seen('m2'), seen(replies=['m3']), seen()])}
            for count, chat in ((1000, 'c2'), (1001, 'c2'), (1001, 'c1')):
                filler = [Message('x%d' % i, chat, i, at(i)) for i in range(6, count + 1)]
                current = binding()
                current.message_sequence = count + 1
                for status, linked, timeline in product(('disabled', 'withdrawn'), (False, True), (False, True)):
                    items = {(A, 'manual'): status, (A, 'pace'): 'disabled' if linked else 'active'}
                    origins = [(A, 'pace', rows[:1])] if linked else []
                    with self.subTest(removal=removal, count=count, chat=chat, status=status,
                                      linked=linked, timeline=timeline):
                        db = MissingCurrent(rows + filler, items=items, origins=origins, records=records)
                        result = mask.read_mask(db, current, refs(*rows), timeline=timeline)
                        self.assertEqual(result.within_conversation, count > 1000)
                        self.assertEqual(result.dropped, set())
                        self.assertEqual(result.masked, {'m1', 'm2'} if linked else {'m2'})
                        self.assertTrue({'m2', 'm3', 'm4'} <= result.withheld)
                        # The legacy cutoff still governs replies in a very long chat.
                        if chat != 'c1':
                            self.assertNotIn('m5', result.withheld)
                        query, = [params for sql, params in db.statements if 'raw_input' in sql]
                        self.assertEqual('m1' in query[-1], not linked)
                        if count > 1000:
                            self.assertEqual(query[:3], (A, 'c1', 'g'))
                            expected = rows[1:] if linked else rows
                            self.assertEqual(set(query[-1]), {row.mid for row in expected})

    def test_active_manual_item_and_another_accounts_stop_do_not_trigger_a_read(self):
        rows = [turn(1, 'Please remove my quiet hotel preference.'), turn(2, 'Next?')]
        for cap in (1, 1000):
            db = AccountDb(rows, items={(A, 'manual'): 'active', (B, 'manual'): 'disabled'},
                           records={(A, 'm1'): [given(), seen()], (A, 'm2'): [given(), seen('m1')]})
            with patch.object(mask, 'MAX_SCAN', cap):
                result = mask.read_mask(db, binding(), refs(*rows), timeline=True)
            self.assertFalse(result.masked or result.dropped or result.withheld)
            self.assertFalse(any('raw_input' in sql for sql, _ in db.statements))


def check_edit_pg():
    """Run this file directly for the signed, offline PG17 regression (#2643, R3199)."""
    import json
    import os
    from hashlib import sha256
    from pathlib import Path
    import sys
    import tempfile
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from eval.multiturn.tests.memory_removal_pg import CASE, SESSION, SAVE, Fixture, EVAL_SUBJECT_TOKEN, assemble
    from cj_api.local_app import ISSUER, LocalDatabase, scope_for

    def exercise(rep, locale, source, value, booking, operation, manual=False, *, inject_error=False):
        handle = chain.open(CASE, rep, folder)
        headers = chain._headers(handle)

        def send(mid, text, reply):
            chain.fixture_reply = lambda *_: reply
            turn = dict(id=mid, user=text, locale=locale if mid in ('m1', 'm2') else 'en')
            result = chain.send(handle, SESSION, turn)
            assert result.status == 'completed' and result.answer and not result.error
            _check_booking_audit(result.audit)
            return result

        def read():
            result = chain.api.get('/v3/memories', params={'limit': 100}, headers=headers)
            assert result.status_code == 200
            row, = result.json()['items']
            return row

        def change(row, action, status, **extra):
            command = row['command']
            data = dict(version='MEMORY-management.2', action_id='act-' + action, operation=action,
                        item_id=command['item_id'], expected_version=row['version'],
                        expected_source_version=command['source_version'], **extra)
            route = '/v2/memory-management-actions'
            if action == 'withdraw':
                route = '/v2/memory-withdrawal-actions'
                data.update(version='MEMORY-STOP-USE@2', source_id=command['source_id'])
            response = chain.api.post(route, headers=headers, content=json.dumps(data).encode())
            assert response.status_code == 200
            current = read()
            assert current['status'] == status and current['version'] == response.json()['receipt']['version']
            return current

        if manual:
            data = dict(version='MEMORY-manual.2', operation_id='save-hotel', item_id='hotel', subject='self',
                        slot='lodging.style', kind='preference', text=value, extent='long_term',
                        occurred_at='synthetic', context=None)
            result = chain.api.post('/v2/memories', headers=headers, content=json.dumps(data).encode())
            assert result.status_code == 200
        else:
            saved = send('m1', source, 'Review this choice.')
            assert chain.apply(handle, SAVE['ops'][0], saved)['detail'] == 'remembered'
        initial = read()
        assert initial['status'] == 'active' and initial['command']['slot'] == 'lodging.style'
        current = initial
        if manual:
            assert initial['command']['text'] == value
        elif operation != 'unedited':
            current = change(initial, 'edit', 'active', context=None, text=value)
            assert current['command']['text'] == value
            assert current['command']['source_id'] != initial['command']['source_id']
        quote = 'A quiet hotel would suit you.'
        echo = 'Choose a room away from the street.'
        assert send('m2', booking, quote).answer == quote
        assert send('m3', 'Any other ideas?', echo).answer == echo
        before = json.dumps(chain.current['bodies'], ensure_ascii=False)
        assert booking in before and quote in before
        current = change(current, 'pause', 'disabled')
        if operation == 'withdraw':
            current = change(current, 'withdraw', 'withdrawn')
        if operation != 'unedited':
            assert current['command']['text'] == value

        if manual:
            scope = scope_for(ISSUER, handle['subject'])
            database = LocalDatabase(Path(os.environ['CJ_E2E_CONNINFO']), travel_context=True)
            with database.connect(scope) as db:
                assert db.execute('SELECT COUNT(*) FROM cj_memory_history_origin WHERE scope=%s',
                                  (scope,)).fetchone() == (0,)
                assert db.execute('SELECT COUNT(*) FROM cj_memory_erasure_fence WHERE scope_digest=%s',
                                  (sha256(scope.encode()).hexdigest(),)).fetchone() == (0,)

        captured = []

        def capture(*args, **kwargs):
            context = assemble(*args, **kwargs)
            captured.append({s.number: s.text for s in context.sections})
            return context

        question = 'How can I reach the train station?'
        with patch('cj_api.lio_harness.turn.assemble', capture):
            if inject_error:
                # Fail before metering. The host can still return a successful answer from the old chain.
                with patch('cj_api.lio_harness.turn.run_loop', side_effect=RuntimeError('synthetic')) as loop:
                    with TestCase().assertRaisesRegex(AssertionError, 'outcome=error:RuntimeError'):
                        send('m4', question, 'Use the metro.')
                loop.assert_called_once()
            else:
                send('m4', question, 'Use the metro.')
        sections, = captured
        assert tuple(sections) == ('1', '2', '3', '4', '5a', '5', '6', '7')
        wire = json.dumps(chain.current['bodies'], ensure_ascii=False)
        assert question in wire
        for part in (wire, sections['5']):
            assert (booking in part) == (operation == 'unedited') and 'Any other ideas?' in part
        for part in [wire, *sections.values()]:
            assert all(secret not in part for secret in (source, quote, echo))
            if operation != 'unedited':
                assert value.casefold() not in part.casefold()
        if inject_error:
            print('PASS booking caught post-assembly failure despite legacy answer', flush=True)
        else:
            print('PASS signed booking', locale, operation, 'manual' if manual else 'linked', flush=True)

    cases = [(lang, source, value, booking, operation) for lang, source, value, booking in (
        ('en', 'I prefer boutique hotels.', 'quiet hotel', 'Please remove my reservation at the quiet hotel.'),
        ('zh', '我喜欢精品酒店。', '安静的酒店', '请取消我在安静的酒店的预订。'))
        for operation in ('pause', 'withdraw', 'unedited')]
    cases.extend((lang, value, value, request, operation, True) for lang, value, request in (
        ('en', 'quiet hotel', 'Please remove my quiet hotel preference.'),
        ('zh', '安静的酒店', '请删除我喜欢安静的酒店的记忆。'),
        ('en', 'quiet hotel', 'Please remove my reservation at the quiet hotel.'),
        ('zh', '安静的酒店', '请取消我在安静的酒店的预订。'))
        for operation in ('pause', 'withdraw'))
    chain = Fixture('main-default', mode='fixture')
    chain.profile['env'] = dict(CJ_LIO_DIALOGUE_HISTORY='1', CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON=EVAL_SUBJECT_TOKEN,
        CJ_LIO_HARNESS='1', CJ_LIO_HARNESS_SUBJECTS_JSON=EVAL_SUBJECT_TOKEN, CJ_LIO_MEMORY_MASK='on',
        CJ_LIO_MEMORY_COMMANDS='on', CJ_LIO_MEMORY_GUARD='on', CJ_LIO_MEMORY_EXTRACT_GATE='1',
        CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON=EVAL_SUBJECT_TOKEN)
    with tempfile.TemporaryDirectory() as folder:
        try:
            chain.prepare([CASE], len(cases) + 1, folder)
            for rep, case in enumerate(cases, 1):
                exercise(rep, *case)
            exercise(len(cases) + 1, *cases[0], inject_error=True)
        finally:
            chain.finish()


if __name__ == '__main__':
    check_edit_pg()
