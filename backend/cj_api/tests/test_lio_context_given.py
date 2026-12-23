"""P-3 follow-up (#2643): the record of which earlier originals and replies a RUN's models were given as text."""
import json
import os
import re
import unittest
from pathlib import Path

from cj_message import lio_context_given as c

ROOT = Path(__file__).resolve().parents[3]


class Noting(unittest.TestCase):
    def setUp(self):
        c.forget('r1')

    def test_take_gives_digests_only_and_forgets_the_run(self):
        c.begin('r1')
        c.note('r1', originals=['m1', 'm2'], replies=['m1'])
        c.note('r1', originals=['m2'])
        value = c.take('r1', memory=True)
        self.assertTrue(value.startswith(c.CONTEXT_EFFECT))
        record = json.loads(value.removeprefix(c.CONTEXT_EFFECT))
        self.assertEqual(record, dict(memory=True, complete=True, originals=sorted([c.message_digest('m1'), c.message_digest('m2')]),
                                      replies=[c.message_digest('m1')], derived=False, trips=[], drafts=[]))
        self.assertNotIn('m1', value)
        self.assertIsNone(c.take('r1', memory=True))
        parsed = c.parse_context(value)
        self.assertEqual((parsed.memory, parsed.originals, parsed.replies),
                         (True, frozenset(record['originals']), frozenset(record['replies'])))

    def test_no_record_unless_the_worker_began_the_run_and_notes_from_before_begin_count(self):
        c.note('r1', originals=['m1'])
        c.forget('r1')
        c.note('r1', originals=['m1'])
        self.assertIsNone(c.take('r1', memory=False))          # never begun: the mask was off
        c.note('r1', originals=['m1'])                         # a reader ran before the worker began
        c.begin('r1')
        c.note('r2', originals=['m2'])
        self.assertEqual(c.parse_context(c.take('r1', memory=False)).originals, {c.message_digest('m1')})
        c.forget('r2')

    def test_originals_read_while_suspended_are_not_noted_but_replies_are(self):
        c.begin('r1')
        with c.suspended('r1'):
            c.note('r1', originals=['m1'], replies=['m2'])
        c.note('r1', originals=['m3'])
        parsed = c.parse_context(c.take('r1', memory=False))
        self.assertEqual((parsed.originals, parsed.replies), ({c.message_digest('m3')}, {c.message_digest('m2')}))

    def test_a_suspension_holds_for_its_own_execution_context_and_run_only(self):
        import threading
        c.begin('r1')
        with c.suspended('r1'):
            # Another thread reading for the same RUN meanwhile (say, the safety originals) still notes; so does
            # another RUN in this context.
            worker = threading.Thread(target=lambda: c.note('r1', originals=['m4']))
            worker.start()
            worker.join()
            c.note('r2', originals=['m5'])
        parsed = c.parse_context(c.take('r1', memory=False))
        self.assertEqual(parsed.originals, {c.message_digest('m4')})
        c.begin('r2')
        self.assertEqual(c.parse_context(c.take('r2', memory=False)).originals, {c.message_digest('m5')})

    def test_too_many_or_a_failed_reader_gives_an_incomplete_record(self):
        c.begin('r1')
        c.note('r1', originals=['m%d' % i for i in range(c.MAX_IDS + 1)])
        value = c.take('r1', memory=False)
        self.assertIsNone(c.parse_context(value))
        self.assertFalse(json.loads(value.removeprefix(c.CONTEXT_EFFECT))['complete'])
        c.begin('r1')
        c.fail('r1')
        self.assertIsNone(c.parse_context(c.take('r1', memory=False)))

    def test_parse_refuses_anything_but_a_complete_record(self):
        good = dict(memory=False, originals=[c.message_digest('m1')], replies=[], derived=True,
                    trips=[dict(t=c.message_digest('t'), v=3)], drafts=[], complete=True)
        def text(**change):
            return c.CONTEXT_EFFECT + json.dumps(dict(good, **change))
        self.assertIsNotNone(c.parse_context(text()))
        for bad in (text(complete=False), text(memory=0), text(originals=['M1']), text(replies='x'), text(derived=1),
                    text(trips=[dict(t='x', v=1)]), text(trips=[dict(t=c.message_digest('t'), v='1')]),
                    c.CONTEXT_EFFECT + json.dumps(dict(good, extra=1)), c.CONTEXT_EFFECT + '{', 'lio_memory_given:{}'):
            self.assertIsNone(c.parse_context(bad), bad)

    def test_a_run_whose_notes_were_forgotten_gets_an_incomplete_record(self):
        c.begin('x0')
        c.note('x0', originals=['m1'])
        for i in range(1, c.MAX_RUNS + 5):
            c.begin('x%d' % i)
        value = c.take('x0', memory=False)
        self.assertIsNotNone(value)
        self.assertIsNone(c.parse_context(value))             # incomplete: the old rule for that reply
        self.assertIsNotNone(c.parse_context(c.take('x%d' % (c.MAX_RUNS + 4), memory=False)))
        for i in range(c.MAX_RUNS + 5):
            c.forget('x%d' % i)


class Derived(unittest.TestCase):
    """Reminders 618: Trip, draft, NEEDS and stored profile reads mark the RUN; Trip and draft versions are kept for
    R-1a's clearing watermark (#2665)."""

    def test_a_derived_read_in_the_running_context_marks_the_run_with_the_version(self):
        c.begin('r1')
        c.note_derived(trip=('trip-1', 3))                # outside `running`: nothing
        with c.running('r1'):
            c.note_derived(trip=('trip-1', 3))
            c.note_derived(draft=('p-1', 2))
        parsed = c.parse_context(c.take('r1', memory=False))
        self.assertTrue(parsed.derived)
        self.assertEqual(parsed.trips, {(c._digest('trip', 'trip-1'), 3)})
        self.assertEqual(parsed.drafts, {(c._digest('draft', 'p-1'), 2)})

    def test_the_noting_cursor_marks_statements_on_derived_tables_that_touched_rows(self):
        class Base:
            rowcount = 0
            def execute(self, query, params=None, **kwargs):
                self.rowcount = self.next_rows
                return self
            def executemany(self, query, params_seq, **kwargs):
                self.rowcount = -1
                return self
        Cursor = c.noting_cursor(Base)
        self.assertIs(c.noting_cursor(Base), Cursor)
        def run(*statements):
            c.begin('r1')
            with c.running('r1'):
                for query, rows in statements:
                    cursor = Cursor(); cursor.next_rows = rows
                    cursor.execute(query)
            return c.parse_context(c.take('r1', memory=False)).derived
        self.assertFalse(run(('SELECT 1 FROM cj_message_receipt', 3), ('SELECT scope FROM cj_trip_scope', 1),
                             ('SELECT version FROM cj_trip_record WHERE scope=%s', 0),
                             ('SELECT version,active FROM cj_travel_context WHERE scope=%s FOR SHARE', 1),
                             ('SELECT pg_advisory_xact_lock_shared(public.cj_needs_fence_key(%s))', 1)))
        self.assertTrue(run(('SELECT * FROM public.cj_travel_context_action a', 1)))
        self.assertTrue(run(('INSERT INTO cj_needs_record VALUES (%s)', 1)))
        self.assertTrue(run(('SELECT c.trip_id FROM x c JOIN cj_trip_record r ON true', 1)))
        self.assertTrue(run(('SELECT version,content FROM cj_trip_record WHERE scope=%s', 1)))
        self.assertTrue(run(('SELECT n.content FROM cj_needs_record n', -1)))
        self.assertTrue(run(('SELECT * FROM cj_trip_proposal', 2)))
        # Outside a RUN the worker executes, nothing is noted.
        c.begin('r1')
        cursor = Cursor(); cursor.next_rows = 1
        cursor.execute('SELECT * FROM cj_trip_record')
        self.assertFalse(c.parse_context(c.take('r1', memory=False)).derived)

    def test_no_statement_names_a_derived_table_where_the_noting_pattern_cannot_see_it(self):
        # Red-line review P3: a quoted identifier or a comma join would slip past _DERIVED_TABLE.
        quoted = re.compile(r'\\?"(?:public\\?"?\.\\?"?)?cj_(?:trip|needs|travel)_[a-z0-9_]+\\?"')
        comma = re.compile(r'(?i:\bfrom\b)[^;\'"]*?,\s*(?:public\.)?cj_(?:trip|needs|travel)_[a-z0-9_]+')
        digit = re.compile(r'cj_(?:trip|needs|travel)_[a-z_]*[0-9]')
        found = [(path.relative_to(ROOT).as_posix(), pattern.pattern[:20])
                 for path in (ROOT / 'backend').rglob('*.py') if '/tests/' not in path.relative_to(ROOT).as_posix()
                 for pattern in (quoted, comma, digit) if pattern.search(path.read_text(encoding='utf-8'))]
        self.assertEqual(found, [])
        self.assertTrue(c._DERIVED_TABLE.search('select x from public.cj_trip_record r'))

    def test_instrumenting_again_keeps_one_noting_cursor(self):
        # Red-line review P0: a pooled connection is instrumented at every checkout and keeps its cursor_factory.
        import psycopg
        connection = psycopg.Connection.__new__(psycopg.Connection)
        connection.cursor_factory = psycopg.Cursor
        c.instrument(connection)
        first = connection.cursor_factory
        for _ in range(1000):
            c.instrument(connection)
        self.assertIs(connection.cursor_factory, first)
        self.assertEqual(first.__name__, 'NotingCursor')
        self.assertEqual(sum(1 for k in first.__mro__ if getattr(k, '__name__', '').startswith('Noting')), 1)
        self.assertIs(c.noting_cursor(first), first)

    def test_both_worker_databases_install_the_noting_cursor(self):
        for relative, count in (('backend/cj_api/local_app.py', 1), ('backend/cj_api/supabase_test_database.py', 2)):
            source = (ROOT / relative).read_text(encoding='utf-8')
            self.assertEqual(source.count('instrument('), count, relative)
        pattern = re.compile(c.CONNECTION_PATTERN)
        found = {path.relative_to(ROOT).as_posix() for path in (ROOT / 'backend').rglob('*.py')
                 if '/tests/' not in path.relative_to(ROOT).as_posix()
                 and pattern.search(path.read_text(encoding='utf-8'))}
        self.assertEqual(found, set(c.WORKER_CONNECTIONS) | set(c.OTHER_CONNECTIONS),
                         'a new connection factory: if the worker can use it, install the noting cursor (instrument)')
        for relative in c.WORKER_CONNECTIONS:
            self.assertIn('instrument(', (ROOT / relative).read_text(encoding='utf-8'), relative)
        self.assertIn('with running(binding.run_id):', (ROOT / 'backend/agent/cj_agent/worker.py').read_text(encoding='utf-8'))


class NoMemoryRun(unittest.TestCase):
    """Review by R: a RUN without a Memory run is recorded memory=false and read as given no item. That holds only if
    nothing earlier brings Memory back: a stored exploration profile's Memory facts are dropped when it is restored
    without a Memory run (they are rebuilt from the current capture only)."""

    def test_a_stored_profile_with_memory_facts_restored_without_a_memory_run_has_none(self):
        from types import SimpleNamespace
        from cj_api.lio_exploration_profile import memory_prefill, merge, restore, snapshot
        payload = json.dumps(dict(items=[dict(subject='self', slot='travel.pace', source_id='m-pace', source_version=1,
                                              version=1, text='Quiet travel pace, please.')]))
        run = SimpleNamespace(payload=payload)
        profile = merge({}, (), memory_prefill(run))
        self.assertEqual({fact.state for fact in profile.values()}, {'memory'})
        raw = json.dumps(snapshot(profile), separators=(',', ':'), sort_keys=True)
        self.assertEqual(restore(raw, (), None), {})
        self.assertNotIn('Quiet travel pace', json.dumps(snapshot(restore(raw, (), None))))
        # With a Memory run the fact comes back from that run, not from the stored copy.
        self.assertEqual({fact.state for fact in restore(raw, (), run).values()}, {'memory'})

    def test_memory_says_whether_the_run_had_a_memory_run_not_how_many_items_it_gave(self):
        c.begin('r1')
        self.assertTrue(c.parse_context(c.take('r1', memory=True)).memory)     # a Memory run that gave nothing
        c.begin('r1')
        self.assertFalse(c.parse_context(c.take('r1', memory=False)).memory)   # no Memory run at all
        source = (ROOT / 'backend/agent/cj_agent/worker.py').read_text(encoding='utf-8')
        self.assertIn("take(binding.run_id, memory=self.memory_run is not None)", source)


class Readers(unittest.TestCase):
    def test_every_module_that_reads_originals_or_replies_is_listed(self):
        pattern = re.compile(c.READ_PATTERN)
        found = set()
        for path in (ROOT / 'backend').rglob('*.py'):
            relative = path.relative_to(ROOT).as_posix()
            if '/tests/' in relative or relative.startswith('backend/.') or 'site-packages' in relative:
                continue
            if pattern.search(path.read_text(encoding='utf-8')) and not relative.startswith(tuple(c.NOT_MODEL_AREAS)):
                found.add(relative)
        listed = set(c.READERS) | set(c.NOT_MODEL)
        self.assertEqual(found - listed, set(), 'a new reader of earlier originals or replies: note what it gives a model '
                                                '(lio_context_given) and list it in READERS, or list it in NOT_MODEL')
        self.assertEqual(listed - found, set(), 'listed but no longer reads')
        self.assertEqual(set(c.READERS) & set(c.NOT_MODEL), set())

    def test_every_read_of_an_earlier_original_through_the_message_repository_is_listed(self):
        pattern = re.compile(c.STORE_PATTERN)
        found = {path.relative_to(ROOT).as_posix() for path in (ROOT / 'backend').rglob('*.py')
                 if '/tests/' not in path.relative_to(ROOT).as_posix()
                 and pattern.search(path.read_text(encoding='utf-8'))}
        self.assertEqual(found, set(c.STORE_READERS), 'a new read of another message through the repository: if it '
                                                       'reaches a model, note it (lio_context_given); then list it')
        self.assertTrue(pattern.search('worker.messages.query(older_id)'))
        self.assertIsNone(pattern.search('worker.messages.query(binding.message_id)'))


class Chunking(unittest.TestCase):
    def tearDown(self):
        c.forget('r-chunk')

    def test_split_effects_keeps_short_and_non_matching_values_unchanged(self):
        c.begin('r-chunk')
        c.note('r-chunk', originals=['m1'], replies=['m1'])
        short = c.take('r-chunk', memory=True)
        self.assertEqual(c.split_effects(short), (short,))
        for raw in (None, 'other-record', c.CONTEXT_EFFECT + '{bad', 'lio_memory_given:{}'):
            self.assertEqual(c.split_effects(raw), (raw,))

    def test_split_effects_bounds_large_complete_records_losslessly(self):
        from cj_api.lio_memory_mask import _merged
        c.begin('r-chunk')
        origs = [f'o-{i}' for i in range(60)]
        reps = [f'r-{i}' for i in range(60)]
        c.note('r-chunk', originals=origs, replies=reps)
        c.note_derived('r-chunk', trip=('trip-1', 3), draft=('draft-1', 2))
        raw = c.take('r-chunk', memory=True)
        self.assertGreater(len(raw.encode('utf-8')), 2704)
        chunks = c.split_effects(raw)
        self.assertGreater(len(chunks), 4)
        self.assertEqual(len(set(chunks)), len(chunks))
        parsed = []
        for chunk in chunks:
            self.assertLessEqual(len(chunk.encode('utf-8')), c.MAX_EFFECT_BYTES)
            item = c.parse_context(chunk)
            self.assertIsNotNone(item)
            self.assertEqual((item.memory, item.derived), (True, True))
            parsed.append(item)
        merged = _merged(parsed)
        self.assertEqual(merged.originals, {c.message_digest(m) for m in origs})
        self.assertEqual(merged.replies, {c.message_digest(m) for m in reps})
        self.assertEqual(merged.trips, {(c._digest('trip', 'trip-1'), 3)})
        self.assertEqual(merged.drafts, {(c._digest('draft', 'draft-1'), 2)})

    def test_split_effects_collapses_oversized_incomplete_and_single_entry_overflow(self):
        c.begin('r-chunk')
        c.note('r-chunk', originals=[f'm-{i}' for i in range(c.MAX_IDS + 1)])
        raw = c.take('r-chunk', memory=True)
        self.assertGreater(len(raw.encode('utf-8')), 2704)
        compact_one, = c.split_effects(raw)
        self.assertLessEqual(len(compact_one.encode('utf-8')), c.MAX_EFFECT_BYTES)
        self.assertIsNone(c.parse_context(compact_one))
        payload = json.loads(compact_one.removeprefix(c.CONTEXT_EFFECT))
        self.assertEqual(payload, dict(memory=True, derived=False, originals=[], replies=[], trips=[], drafts=[], complete=False))
        # Pathological max_bytes smaller than one entry also fails closed compactly.
        tiny, = c.split_effects(c._dump(False, True, [c.message_digest('a')], [], [], [], True), max_bytes=120)
        self.assertIsNone(c.parse_context(tiny))

    def test_clear_notes_drops_context_lists_but_keeps_begun_failed_and_derived(self):
        c.begin('r-chunk')
        c.note('r-chunk', originals=['m1'], replies=['m1'])
        c.note_derived('r-chunk', trip=('t1', 1))
        c.fail('r-chunk')
        c.clear_notes('r-chunk')
        payload = json.loads(c.take('r-chunk', memory=False).removeprefix(c.CONTEXT_EFFECT))
        self.assertEqual(payload, dict(memory=False, derived=True, originals=[], replies=[], trips=[], drafts=[], complete=False))
        c.begin('r-chunk')
        c.note('r-chunk', originals=['m1'], replies=['m1'])
        c.clear_notes('r-chunk')
        parsed = c.parse_context(c.take('r-chunk', memory=False))
        self.assertEqual((parsed.originals, parsed.replies, parsed.trips, parsed.drafts), (frozenset(), frozenset(), frozenset(), frozenset()))


if __name__ == '__main__':
    unittest.main()
