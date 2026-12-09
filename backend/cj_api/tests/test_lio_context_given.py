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
                                      replies=[c.message_digest('m1')]))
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
        good = dict(memory=False, originals=[c.message_digest('m1')], replies=[], complete=True)
        def text(**change):
            return c.CONTEXT_EFFECT + json.dumps(dict(good, **change))
        self.assertIsNotNone(c.parse_context(text()))
        for bad in (text(complete=False), text(memory=0), text(originals=['M1']), text(replies='x'),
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


class Readers(unittest.TestCase):
    def test_every_module_that_reads_originals_or_replies_is_listed(self):
        pattern = re.compile(c.READ_PATTERN)
        found = set()
        for path in (ROOT / 'backend').rglob('*.py'):
            relative = path.relative_to(ROOT).as_posix()
            if '/tests/' in relative or relative.startswith('backend/.') or 'site-packages' in relative:
                continue
            if pattern.search(path.read_text(encoding='utf-8')):
                found.add(relative)
        listed = set(c.READERS) | set(c.NOT_MODEL)
        self.assertEqual(found - listed, set(), 'a new reader of earlier originals or replies: note what it gives a model '
                                                '(lio_context_given) and list it in READERS, or list it in NOT_MODEL')
        self.assertEqual(listed - found, set(), 'listed but no longer reads')
        self.assertEqual(set(c.READERS) & set(c.NOT_MODEL), set())


if __name__ == '__main__':
    unittest.main()
