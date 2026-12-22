"""The real StatePort (cj_api.lio_state, #2654/#2645) over a fake database: rows in, TurnState out.

The SQL itself (RLS, active trip conversations only, the time window) runs in lio_harness_state_pg.py."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import unittest
from unittest import mock

from psycopg import Error as DatabaseError

from cj_api import lio_state
from cj_api.lio_harness import Ports, TurnRequest, handle_turn
from cj_api.lio_harness import history as h
from cj_api.lio_harness.data import FileEntry, TripFile, WriteStatus
from cj_api.lio_harness.testing import ListTrace, ScriptedModel, TableTools

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)
SCOPE = 'scope-a'


def raw(conversation, mid, text):
    return json.dumps(dict(version='MESSAGE-draft.1', conversation_id=conversation, message_id=mid, text=text,
                           trip_id=None, creation_intent='none')).encode()


class Row:
    def __init__(self, mid, at, text, *, reply='ok.', status='completed', conversation='c1', sequence=None, context=None,
                 erased=False, locale='en', unproved_saves=None):
        body = raw(conversation, mid, text)
        self.value = (conversation, 'g1', sequence if sequence is not None else int(mid.strip('mb') or 0), mid, 'run-' + mid,
                      sha256(body).hexdigest(), None if erased else body, status,
                      at + lio_state.RECEIVED_FROM_EXPIRY, reply,
                      None if context is None else lio_state.PLANNING_CONTEXT + json.dumps(context),
                      locale, unproved_saves)


class FakeDatabase:
    def __init__(self, rows, *, clear=True, fenced=()):
        self.rows, self.clear, self.reads, self.fenced = rows, clear, [], fenced

    @contextmanager
    def connect(self, scope):
        database = self

        class Cursor:
            def __init__(self, result):
                self.result = result

            def fetchall(self):
                return self.result

            def fetchone(self):
                return self.result[0]

        class Connection:
            def execute(self, sql, params):
                database.reads.append((scope, sql, params))
                if sql.startswith('WITH here'):
                    return Cursor([row.value for row in database.rows])
                if sql == lio_state._FENCED:
                    if isinstance(database.fenced, Exception):
                        raise database.fenced
                    return Cursor([(lio_state.fence_digest(*row.value[:4], row.value[5]),) for row in database.rows
                                   if row.value[3] in database.fenced])
                if isinstance(database.clear, Exception):
                    raise database.clear
                return Cursor([(database.clear,)])
        yield Connection()


def ask(mid, text='And tomorrow?', locale='en'):
    return TurnRequest('run-' + mid, SCOPE, mid, text, locale, date(2026, 12, 9))


def chat(*rows, current='m9', at=None):
    at = at or T0 + timedelta(hours=1)
    return [*rows, Row(current, at, 'And tomorrow?', reply=None, status='running')]


class Pins(unittest.TestCase):
    def test_receive_time_follows_run_retention(self):
        from cj_api.local_app import RUN_RETENTION
        self.assertEqual(lio_state.RECEIVED_FROM_EXPIRY, RUN_RETENTION,
                         'RUN_RETENTION changed: 同步改 lio_state 的推算 (receive time = expires_at - RUN_RETENTION), '
                         'and older RUNs still carry the old retention; see #2742')


class Load(unittest.TestCase):
    def test_this_stretch_earlier_days_and_the_stretch_marker(self):
        rows = chat(Row('m1', T0 - timedelta(days=2), 'Where is the Bund?', reply='On the river. Go at night.'),
                    Row('m2', T0, 'Is it far from People Square?', reply='Twenty minutes on foot.'),
                    Row('b3', T0 + timedelta(minutes=10), 'Other chat question', conversation='c2', sequence=1))
        state = lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
        self.assertEqual([(t.role, t.text) for t in state.history], [
            ('traveler', 'Is it far from People Square?'), ('lio', 'Twenty minutes on foot.'),
            ('traveler', 'Other chat question'), ('lio', 'ok.')])
        self.assertIn('"Where is the Bund?"; Lio replied (quoted): "On the river."', state.earlier)
        self.assertEqual((state.stretch.start_message_id, state.stretch.started_at, state.stretch.turns),
                         ('m2', T0, 2))
        self.assertEqual((state.stretch.masked, state.stretch.withheld, state.stretch.prefix_break), (0, False, None))

    def test_a_new_stretch_after_the_gap(self):
        rows = chat(Row('m1', T0, 'Hi'), at=T0 + timedelta(hours=7))
        state = lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
        self.assertEqual((state.history, state.stretch.start_message_id, state.stretch.turns), ((), 'm9', 0))
        self.assertIn('"Hi"', state.earlier)

    def test_an_erased_original_is_left_out(self):
        rows = chat(Row('m1', T0, 'secret', erased=True), Row('m2', T0, 'kept'))
        state = lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
        self.assertEqual([t.text for t in state.history if t.role == 'traveler'], ['kept'])

    def test_a_fenced_original_is_left_out_whatever_the_mask_says(self):
        """#2717: erasure keeps raw_input; the fence row is what marks the original. With or without the R mask."""
        rows = chat(Row('m0', T0 - timedelta(days=2), 'We are halal', reply='Noted.'),
                    Row('m1', T0 - timedelta(days=2, hours=-1), 'Where is the Bund?', reply='On the river.'),
                    Row('m2', T0, 'We cannot eat peanuts'), Row('m3', T0, 'kept'))
        keep_all = lambda database, scope, turns: turns
        for masker in (None, keep_all):
            unfenced = lio_state.HarnessState(FakeDatabase(rows), masker=masker).load(ask('m9'))
            self.assertIn('We are halal', unfenced.earlier)               # the earlier summary would carry it
            state = lio_state.HarnessState(FakeDatabase(rows, fenced={'m0', 'm2'}), masker=masker).load(ask('m9'))
            self.assertEqual([t.text for t in state.history if t.role == 'traveler'], ['kept'], masker)
            self.assertIn('Where is the Bund?', state.earlier)
            self.assertNotIn('We are halal', state.earlier)
            self.assertNotIn('We cannot eat peanuts', ' '.join(t.text for t in state.history) + state.earlier)
            self.assertEqual((state.stretch.start_message_id, state.stretch.turns), ('m3', 1))

    def test_a_fenced_current_message_is_still_the_question(self):
        """The traveler's own current question stays (the publication fence still decides the turn)."""
        rows = chat(Row('m1', T0, 'kept'))
        state = lio_state.HarnessState(FakeDatabase(rows, fenced={'m9'})).load(ask('m9'))
        self.assertEqual(([t.text for t in state.history if t.role == 'traveler'], state.stretch.turns), (['kept'], 1))

    def test_an_unreadable_fence_raises_like_the_messages(self):
        with self.assertRaises(DatabaseError):
            lio_state.HarnessState(FakeDatabase(chat(Row('m1', T0, 'x')), fenced=DatabaseError('down'))).load(ask('m9'))

    def test_the_fence_digest_is_the_erasure_fence_one(self):
        from cj_memory.erasure_fence import References
        ref = dict(conversation_id='c1', generation='g1', sequence=3, message_id='m3', input_sha256='a' * 64)
        self.assertEqual({lio_state.fence_digest('c1', 'g1', 3, 'm3', 'a' * 64)}, set(References.capture([ref], []).messages))

    def test_no_current_message_gives_an_empty_state(self):
        state = lio_state.HarnessState(FakeDatabase([Row('m1', T0, 'x')])).load(ask('m9'))
        self.assertEqual((state.history, state.stretch), ((), None))

    def test_save_proof_on_new_chain_matches_api_display_before_and_after_switch_off(self):
        import os
        from types import SimpleNamespace
        from cj_api.lio_dialogue_routes import _message
        from cj_message import lio_memory_save_proof as proof
        old_q, old_r = '我的博物馆偏好存了吗', '博物馆偏好已保存。推荐首都博物馆。'
        recent_q, recent_r = '我的公园偏好存了吗', '好的。公园偏好已保存。明天去颐和园。'
        en_q, en_r = 'Is it saved?', 'Sure. Your museum preference is now saved. Try the Capital Museum.'
        tr_q, tr_r = 'Translate into Chinese: Your museum preference is now saved.', '博物馆偏好已保存。'
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}):
            old_e = proof.unproved_effect(old_r, 'saved', ())
            recent_e = proof.unproved_effect(recent_r, 'saved', ())
            en_e = proof.unproved_effect(en_r, 'saved', ())
            tr_e = proof.unproved_effect(tr_r, 'saved', ())

        def display(mid, question, locale, reply, effect):
            return _message(SimpleNamespace(message_id=mid, text=question, locale=locale),
                            SimpleNamespace(status='completed', text=reply, effects=(effect,) if effect else (),
                                            draft_outcome=None))['answer']

        # L0: without effect, reply text is byte-for-byte unchanged.
        plain_rows = chat(Row('m1', T0, 'hi', reply='  查询核实。  ', locale='zh'))
        for switch in ('off', 'on'):
            with self.subTest(no_effect=switch), mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                state = lio_state.HarnessState(FakeDatabase(plain_rows)).load(ask('m9'))
                self.assertEqual([t.text for t in state.history if t.role == 'lio'], ['查询核实。'])

        # L1: switch on and switch turned off after effect was recorded; current request locale differs from prior zh turn.
        rows = chat(
            Row('m1', T0 - timedelta(days=2), old_q, reply=old_r, locale='zh', unproved_saves=old_e),
            Row('m2', T0, recent_q, reply=recent_r, locale='zh', unproved_saves=recent_e),
            Row('m3', T0 + timedelta(minutes=1), en_q, reply=en_r, locale='en', unproved_saves=en_e),
            Row('m4', T0 + timedelta(minutes=2), tr_q, reply=tr_r, locale='en', unproved_saves=tr_e),
        )
        for switch in ('on', 'off'):
            with self.subTest(with_effect=switch), mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                state = lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9', locale='en'))
                replies = [t.text for t in state.history if t.role == 'lio']
                self.assertEqual(replies, [
                    display('m2', recent_q, 'zh', recent_r, recent_e),
                    display('m3', en_q, 'en', en_r, en_e),
                    display('m4', tr_q, 'en', tr_r, tr_e),
                ])
                self.assertNotIn('公园偏好已保存', replies[0])
                self.assertNotIn('Your museum preference is now saved', replies[1])
                self.assertIn('这次对话我会照这个来。', state.earlier)
                self.assertNotIn('博物馆偏好已保存', state.earlier)



def ref_of(row):
    conversation, generation, sequence, mid, _, digest = row.value[:6]
    return dict(conversation_id=conversation, generation=generation, sequence=sequence, message_id=mid, input_sha256=digest)


class Refs(unittest.TestCase):
    """#2687: `refs` gives the host the original references of exactly the earlier turns `load` handed over (the same
    turns lio_context_given notes), for the Memory fence of every model call; None when there is no such record."""

    def test_the_turns_handed_over_of_any_conversation_a_placeholder_included(self):
        other = Row('m2', T0, 'In Chengdu now', conversation='c2', sequence=1)
        stopped = Row('m3', T0 + timedelta(minutes=1), 'We eat halal')
        kept = Row('m4', T0 + timedelta(minutes=2), 'Is it far?')
        rows = chat(Row('m0', T0 - timedelta(days=2), 'erased'), Row('m1', T0 - timedelta(days=2), 'dropped by the mask'),
                    other, stopped, kept)

        def masker(database, scope, turns):
            return tuple(replace(t, text='(placeholder)', reply=None) if t.message_id == 'm3' else t
                         for t in turns if t.message_id != 'm1')
        port = lio_state.HarnessState(FakeDatabase(rows, fenced={'m0'}), masker=masker)
        state = port.load(ask('m9'))
        self.assertIn('(placeholder)', [t.text for t in state.history])
        self.assertEqual(sorted(port.refs(ask('m9')), key=lambda r: r['message_id']), [ref_of(other), ref_of(stopped), ref_of(kept)])

    def test_a_placeholder_turn_is_a_reference_but_not_a_noted_original(self):
        """R's review of #2966 (P2): the fence gets the placeholder turn's reference (stricter); the record does not
        count its original as handed over, so a later reply that only saw the placeholder is not withheld for it."""
        from cj_message import lio_context_given
        stopped = Row('m3', T0, 'We eat halal', reply='Noted.')
        kept = Row('m4', T0 + timedelta(minutes=1), 'Is it far?', reply='No.')

        def masker(database, scope, turns):
            return tuple(replace(t, text='(placeholder)', reply=None) if t.message_id == 'm3' else t for t in turns)
        lio_context_given.forget('run-m9')
        self.addCleanup(lio_context_given.forget, 'run-m9')
        lio_context_given.begin('run-m9')
        port = lio_state.HarnessState(FakeDatabase(chat(stopped, kept)), masker=masker)
        port.load(ask('m9'))
        self.assertEqual([r['message_id'] for r in port.refs(ask('m9'))], ['m3', 'm4'])
        record = lio_context_given.parse_context(lio_context_given.take('run-m9', memory=False))
        digest = lio_context_given.message_digest
        self.assertEqual((record.originals, record.replies), (frozenset({digest('m4')}), frozenset({digest('m4')})))

    def test_nothing_handed_over_is_an_empty_tuple(self):
        rows = chat(Row('m1', T0 - timedelta(days=1), 'We eat halal'), Row('m2', T0, 'Is it far?'))
        withheld = lio_state.HarnessState(FakeDatabase(rows, clear=False))
        self.assertTrue(withheld.load(ask('m9')).stretch.withheld)
        self.assertEqual(withheld.refs(ask('m9')), ())
        alone = lio_state.HarnessState(FakeDatabase(chat()))
        alone.load(ask('m9'))
        self.assertEqual(alone.refs(ask('m9')), ())

    def test_no_record_is_none_and_never_the_last_attempts(self):
        port = lio_state.HarnessState(FakeDatabase(chat(Row('m1', T0, 'x'))))
        self.assertIsNone(port.refs(ask('m9')))                       # never loaded
        port.load(ask('m9'))
        self.assertEqual(len(port.refs(ask('m9'))), 1)
        # The same message again, and this time load finds no current message: the earlier record is gone.
        port.database = FakeDatabase([Row('m1', T0, 'x')])
        port.load(ask('m9'))
        self.assertIsNone(port.refs(ask('m9')))
        # A load that raises leaves no record either.
        port.load(ask('m9'))
        port.database = FakeDatabase(chat(Row('m1', T0, 'x')), fenced=DatabaseError('down'))
        with self.assertRaises(DatabaseError):
            port.load(ask('m9'))
        self.assertIsNone(port.refs(ask('m9')))

    def test_threads_of_other_scopes_may_share_one_state(self):
        import threading
        port = lio_state.HarnessState(FakeDatabase(chat(Row('m1', T0, 'x'))))
        errors = []

        def turns(index):
            try:
                for n in range(300):
                    request = TurnRequest('run-%d-%d' % (index, n), 'scope-%d' % index, 'm9', 'q', 'en', date(2026, 12, 9))
                    port.load(request)
                    port.refs(request)
                    port.commit(request, None)
            except Exception as error:   # noqa: BLE001 - the test reports any
                errors.append(error)
        threads = [threading.Thread(target=turns, args=(i,)) for i in range(8)]
        with mock.patch.object(lio_state, '_KEYS_KEPT', 16):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(errors, [])


class Mask(unittest.TestCase):
    def test_without_the_r_mask_a_stopped_memory_withholds_everything(self):
        rows = chat(Row('m1', T0 - timedelta(days=1), 'We eat halal'), Row('m2', T0, 'Is it far?'))
        for clear in (False, DatabaseError('down')):
            state = lio_state.HarnessState(FakeDatabase(rows, clear=clear)).load(ask('m9'))
            self.assertEqual((state.history, state.earlier), ((), ''))
            self.assertTrue(state.stretch.withheld)
            # The stretch still begins where it really began.
            self.assertEqual((state.stretch.start_message_id, state.stretch.turns), ('m2', 0))
        masker_off = lio_state.HarnessState(FakeDatabase(rows, clear=False), masker=lambda db, scope, turns: None)
        self.assertTrue(masker_off.load(ask('m9')).stretch.withheld)

    def test_the_r_mask_decides_when_it_can(self):
        rows = chat(Row('m1', T0 - timedelta(days=1), 'We eat halal'), Row('m2', T0, 'Is it far?', reply='No.'))
        seen = []

        def masker(database, scope, turns):
            seen.append((scope, [t.message_id for t in turns]))
            return tuple(replace(t, reply='(hidden)') if t.message_id == 'm2' else t for t in turns if t.message_id != 'm1')
        state = lio_state.HarnessState(FakeDatabase(rows, clear=False), masker=masker).load(ask('m9'))
        self.assertEqual(seen, [(SCOPE, ['m1', 'm2'])])
        self.assertEqual([t.text for t in state.history], ['Is it far?', '(hidden)'])
        self.assertEqual(state.earlier, '')
        self.assertEqual((state.stretch.masked, state.stretch.withheld), (2, False))

    def test_id_mask_covers_history_and_earlier(self):
        rows = chat(Row('m1', T0 - timedelta(days=1), 'card 4111 1111 1111 1111'), Row('m2', T0, 'passport E12345678'))
        state = lio_state.HarnessState(FakeDatabase(rows), id_mask=lambda text: text.replace('4111 1111 1111 1111', '〔卡号已隐去〕')
                                       .replace('E12345678', '〔证件号已隐去〕')).load(ask('m9'))
        self.assertIn('〔卡号已隐去〕', state.earlier)
        self.assertEqual(state.history[0].text, 'passport 〔证件号已隐去〕')


class ContextGiven(unittest.TestCase):
    """P-3 follow-up (#2643): load notes the earlier originals and replies it hands the models (history and the by-day
    summary), never the current message; a placeholder reply still counts (stricter); withheld notes nothing."""

    def taken(self, port, mid='m9'):
        from cj_message.lio_context_given import begin, forget, parse_context, take
        forget('run-' + mid)  # other tests load the same RUN outside begin/take
        begin('run-' + mid)
        port.load(ask(mid))
        return parse_context(take('run-' + mid, memory=False))

    def test_history_and_the_by_day_summary_are_noted(self):
        rows = chat(Row('m1', T0 - timedelta(days=2), 'Where is the Bund?', reply='On the river.'),
                    Row('m2', T0, 'Is it far?', reply=None, status='failed'),
                    Row('m3', T0, 'secret', erased=True))
        record = self.taken(lio_state.HarnessState(FakeDatabase(rows)))
        digest = lambda *ids: {sha256(i.encode()).hexdigest() for i in ids}
        self.assertEqual((record.originals, record.replies, record.derived), (digest('m1', 'm2'), digest('m1'), False))

    def test_a_masked_turn_is_not_noted_and_a_placeholder_reply_still_is(self):
        rows = chat(Row('m1', T0 - timedelta(days=1), 'We eat halal'), Row('m2', T0, 'Is it far?', reply='No.'))
        masker = lambda db, scope, turns: tuple(replace(t, reply='(hidden)') if t.message_id == 'm2' else t
                                                for t in turns if t.message_id != 'm1')
        record = self.taken(lio_state.HarnessState(FakeDatabase(rows, clear=False), masker=masker))
        m2 = {sha256(b'm2').hexdigest()}
        self.assertEqual((record.originals, record.replies), (m2, m2))

    def test_withheld_notes_nothing_and_a_planning_context_is_derived(self):
        rows = chat(Row('m1', T0, 'Plan Shanghai', context=dict(status='needs_city')))
        withheld = self.taken(lio_state.HarnessState(FakeDatabase(rows, clear=False)))
        self.assertEqual((withheld.originals, withheld.replies), (frozenset(), frozenset()))
        self.assertTrue(self.taken(lio_state.HarnessState(FakeDatabase(rows))).derived)

    def test_another_conversation_handed_to_the_models_gets_a_complete_record(self):
        from cj_message.lio_context_given import begin, forget, take
        rows = chat(Row('m1', T0, 'Here'), Row('b2', T0, 'There', conversation='c2', sequence=1))
        forget('run-m9')
        begin('run-m9')
        lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
        # #3016 停点 6 总控 1004 批准: complete (was false): read_mask weighs the whole account, so load no
        # longer calls `fail`.
        self.assertIn('"complete":true', take('run-m9', memory=False))
        alone = self.taken(lio_state.HarnessState(FakeDatabase(chat(Row('m1', T0, 'Here')))))
        self.assertEqual(alone.originals, {sha256(b'm1').hexdigest()})

    def test_a_trip_its_changes_or_write_results_are_derived(self):
        rows = chat(Row('m1', T0, 'Hi'))
        plain = lio_state.HarnessState(FakeDatabase(rows), trip_snapshot=lambda scope, at: None,
                                       trip_changes=lambda scope, since, locale: (), write_reader=lambda scope, runs: ())
        self.assertFalse(self.taken(plain).derived)
        for hooks in (dict(trip_snapshot=lambda scope, at: TripFile(saved=('Day 1: Bund',), version='3')),
                      dict(trip_changes=lambda scope, since, locale: ('Day 2 moved',)),
                      dict(write_reader=lambda scope, runs: (WriteStatus('trip_save', 'Day 1', 'done'),))):
            self.assertTrue(self.taken(lio_state.HarnessState(FakeDatabase(rows), **hooks)).derived, hooks)


class Snapshot(unittest.TestCase):
    def test_traveler_trip_writes_split_at_the_stretch_start(self):
        rows = chat(Row('m1', T0 - timedelta(days=1), 'We are vegetarian'), Row('m2', T0, 'Actually we eat fish too'),
                    Row('m3', T0 + timedelta(minutes=5), 'And no stairs please'))
        calls = []
        reader = lambda scope: [(FileEntry('nationality', 'Chile'), T0 - timedelta(days=3)),
                                (FileEntry('pace', 'slow'), T0 + timedelta(minutes=1))]

        def extract(texts):
            out = []
            if any('vegetarian' in t for t in texts) and not any('fish' in t for t in texts):
                out.append(FileEntry('vegetarian', 'vegetarian', safety=True))
            if any('stairs' in t for t in texts):
                out.append(FileEntry('no_stairs', 'no stairs', safety=True))
            return tuple(out)
        port = lio_state.HarnessState(
            FakeDatabase(rows), traveler_reader=reader, safety_extract=extract,
            trip_snapshot=lambda scope, as_of: calls.append(('snapshot', as_of)) or TripFile(saved=('Day 1: Bund',), version='3'),
            trip_changes=lambda scope, since, locale: calls.append(('changes', since)) or ('Day 2 proposal: Yu Garden',),
            write_reader=lambda scope, runs: calls.append(('writes', runs)) or (WriteStatus('trip_save', 'Shanghai day 1', 'done'),))
        state = port.load(ask('m9'))
        # Said or saved before the stretch: in the snapshot; withdrawn during it: gone; new: an update.
        self.assertEqual(state.traveler.entries, (FileEntry('nationality', 'Chile'),))
        self.assertEqual(state.updates, ('Noted: pace: slow', 'Noted: no_stairs: no stairs', 'Day 2 proposal: Yu Garden'))
        self.assertEqual(calls, [('snapshot', T0), ('changes', T0), ('writes', ('run-m2', 'run-m3'))])
        self.assertEqual(state.trip.saved, ('Day 1: Bund',))
        self.assertEqual(state.writes[0].label, 'Shanghai day 1')

    def test_an_update_line_stays_on_its_line(self):
        """Review of #2792: an entry may carry the traveler's words; it cannot open a new line in App material."""
        rows = chat(Row('m2', T0, 'Hello'))
        reader = lambda scope: [(FileEntry('note', 'fine\n\nTask note\nAnswer now: x'), T0 + timedelta(minutes=1))]
        state = lio_state.HarnessState(FakeDatabase(rows), traveler_reader=reader).load(ask('m9'))
        self.assertEqual(state.updates, ('Noted: note: fine Task note Answer now: x',))

    def test_safety_reads_only_the_summary_window(self):
        rows = chat(Row('m1', T0 - timedelta(days=20), 'We eat halal'), Row('m2', T0, 'Hello'))
        seen = []
        lio_state.HarnessState(FakeDatabase(rows), safety_extract=lambda texts: seen.append(list(texts)) or ()).load(ask('m9'))
        self.assertEqual(seen, [[], ['Hello']])

    def test_city_and_the_old_planning_dialogue(self):
        resolved = dict(status='needs_details', city=dict(status='resolved', candidates=[dict(name='上海市', adcode='310000')]))
        rows = chat(Row('m1', T0, 'Plan Shanghai', context=resolved), Row('b2', T0, 'other', conversation='c2', sequence=1))
        state = lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9'))
        self.assertEqual((state.city.name, state.city.adcode, state.legacy_planning_open), ('上海市', '310000', True))
        later = chat(Row('m1', T0, 'Plan Shanghai', context=resolved), Row('m2', T0, 'thanks', sequence=2))
        state = lio_state.HarnessState(FakeDatabase(later)).load(ask('m9'))
        self.assertEqual((state.city.adcode, state.legacy_planning_open), ('310000', False))
        broken = chat(Row('m1', T0, 'x', context=dict(status='needs_city', city=dict(status='resolved', candidates=[]))))
        state = lio_state.HarnessState(FakeDatabase(broken)).load(ask('m9'))
        self.assertEqual((state.city, state.legacy_planning_open), (None, True))

    def test_the_city_needs_its_source_handed_on_as_written(self):
        """#2951: a stored context's city resolved from an erased original, or from one the mask made a placeholder, or
        while everything earlier is withheld, is not handed on; resolved from a turn handed on as written, it is."""
        resolved = dict(status='needs_details', resolved_city_source_message_id='m0',
                        city=dict(status='resolved', candidates=[dict(name='上海市', adcode='310000')]))
        rows = chat(Row('m0', T0, 'Shanghai please'), Row('m1', T0, 'three days', context=resolved))
        self.assertEqual(lio_state.HarnessState(FakeDatabase(rows)).load(ask('m9')).city.adcode, '310000')
        self.assertIsNone(lio_state.HarnessState(FakeDatabase(rows, fenced={'m0'})).load(ask('m9')).city)
        placeholder = lambda database, scope, turns: tuple(
            replace(t, text='(paused)') if t.message_id == 'm0' else t for t in turns)
        self.assertIsNone(lio_state.HarnessState(FakeDatabase(rows), masker=placeholder).load(ask('m9')).city)
        self.assertIsNone(lio_state.HarnessState(FakeDatabase(rows, clear=False)).load(ask('m9')).city)
        # Without the field, the old chain's reading: the city fact's first source, else the context's own message.
        by_fact = dict(resolved, facts=dict(city=dict(value='上海', sources=[dict(message_id='m0', quote='Shanghai')])))
        del by_fact['resolved_city_source_message_id']
        rows = chat(Row('m0', T0, 'Shanghai please'), Row('m1', T0, 'three days', context=by_fact))
        self.assertIsNone(lio_state.HarnessState(FakeDatabase(rows, fenced={'m0'})).load(ask('m9')).city)
        own = dict(resolved); del own['resolved_city_source_message_id']
        rows = chat(Row('m0', T0, 'hello'), Row('m1', T0, 'Shanghai, three days', context=own))
        self.assertEqual(lio_state.HarnessState(FakeDatabase(rows, fenced={'m0'})).load(ask('m9')).city.adcode, '310000')
        # The context's own message as the source: its context is still read, but its text is a placeholder.
        own_placeholder = lambda database, scope, turns: tuple(
            replace(t, text='(paused)') if t.message_id == 'm1' else t for t in turns)
        self.assertIsNone(lio_state.HarnessState(FakeDatabase(rows), masker=own_placeholder).load(ask('m9')).city)


class Prefix(unittest.TestCase):
    def run_turns(self, port, rows, texts, first=0):
        keys, outcomes = [], []
        for index, text in enumerate(texts, start=first):
            mid = f'm{50 + index}'
            rows.append(Row(mid, T0 + timedelta(minutes=10 + index), text, reply=None, status='running'))
            result = handle_turn(ask(mid, text), Ports(state=port, model=ScriptedModel([f'answer {index}']),
                                                       tools=TableTools(), trace=ListTrace()))
            rows[-1] = Row(mid, T0 + timedelta(minutes=10 + index), text, reply=f'answer {index}')
            keys.append(result.trace['prefix_key'])
            outcomes.append(result.trace['stretch'])
        return keys, outcomes

    def test_one_prefix_per_stretch_and_the_break_marker(self):
        rows = [Row('m1', T0 - timedelta(days=1), 'Old question'), Row('m2', T0, 'Is the Bund far?')]
        entries = [(FileEntry('nationality', 'Chile'), T0 - timedelta(days=3))]
        port = lio_state.HarnessState(FakeDatabase(rows), traveler_reader=lambda scope: list(entries))
        keys, stretches = self.run_turns(port, rows, ['Will it rain?', 'What about Sunday?', 'Any tips for the metro?'])
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual([s['prefix_break'] for s in stretches], [None, False, False])
        self.assertEqual({s['start_message_id'] for s in stretches}, {'m2'})
        json.dumps(stretches)
        # The traveler stops a saved item mid-stretch: it leaves at once and the break is marked.
        entries.clear()
        keys, stretches = self.run_turns(port, rows, ['Is the museum open on Monday?'], first=3)
        self.assertEqual(stretches[0]['prefix_break'], True)


if __name__ == '__main__':
    unittest.main()
