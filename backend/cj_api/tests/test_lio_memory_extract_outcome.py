"""R-0 #2660: `LioMemoryExtraction.extract_outcome` says what this turn's extraction came to; `extract` is unchanged."""
import json
from types import SimpleNamespace
import unittest

from cj_api import local_lio_memory
from cj_api.local_lio_memory import LioMemoryExtraction, _outcome


def payload(text, slots=('travel.pace', 'travel.interests')):
    data = dict(messages=[dict(ref='m', text=text)], slots=sorted(slots), max_entries=3, max_text_bytes=512)
    return SimpleNamespace(messages=(('user', json.dumps(data, ensure_ascii=False)),), system='')


def output(*entries):
    return json.dumps(dict(version='MEMORY-EXTRACT@2', entries=[
        dict(subject=subject, slot=slot, kind='preference', text=text, extent='long_term', occurred_at='date unknown',
             evidence=[dict(ref='m', quote=text)]) for subject, slot, text in entries]), ensure_ascii=False).encode()


class Outcome(unittest.TestCase):
    def test_an_entry_the_publication_accepts_is_a_candidate(self):
        self.assertEqual(_outcome(payload('I prefer slow-paced trips.'), output(('self', 'travel.pace', 'I prefer slow-paced trips'))),
                         'candidate')

    def test_no_entry_is_none(self):
        self.assertEqual(_outcome(payload('推荐酒店'), output()), 'none')

    def test_entries_the_publication_refuses_are_rejected(self):
        for entries, text in (
                ((('self', 'travel.pace', '我对花生过敏'),), '我对花生过敏'),                 # health (M-2)
                ((('companion:one', 'travel.pace', 'I prefer slow-paced trips'),), 'I prefer slow-paced trips'),  # not self
                ((('self', 'diet.spicy', 'I prefer slow-paced trips'),), 'I prefer slow-paced trips'),  # slot not offered
                ((('self', 'travel.pace', 'I prefer fast trips'),), 'I prefer slow-paced trips')):     # not in the turn
            with self.subTest(entries=entries):
                self.assertEqual(_outcome(payload(text), output(*entries)), 'rejected')

    def test_output_that_cannot_be_read_is_rejected_never_raised(self):
        for bad in (b'', b'{', b'{"entries":3}', b'{"entries":[{"slot":1}]}'):
            self.assertIn(_outcome(payload('I prefer slow-paced trips.'), bad), ('rejected', 'none'))

    def test_v3_off_keeps_legacy_entries_handling(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_MODEL_V3': 'off'}):
            self.assertEqual(_outcome(payload('I prefer slow-paced trips.'), b'{"entries":{}}'), 'none')
            self.assertEqual(_outcome(payload('I prefer slow-paced trips.'), b'{"entries":3}'), 'none')
            no_ver = json.dumps(dict(entries=[dict(
                subject='self', slot='travel.pace', kind='preference', text='I prefer slow-paced trips',
                extent='long_term', occurred_at='date unknown',
                evidence=[dict(ref='m', quote='I prefer slow-paced trips')])])).encode()
            self.assertEqual(_outcome(payload('I prefer slow-paced trips.'), no_ver), 'candidate')


class Paused(unittest.TestCase):
    def test_a_paused_run_reads_prepares_and_calls_nothing(self):
        class Untouchable:
            def __getattr__(self, name):
                raise AssertionError('touched ' + name)
        extraction = LioMemoryExtraction(Untouchable(), Untouchable(), lambda: (_ for _ in ()).throw(AssertionError('credential')))
        worker = SimpleNamespace(lio_memory_paused='r')
        binding = SimpleNamespace(run_id='r', scope='scope', message_id='m')
        self.assertEqual(extraction.extract_outcome(worker, binding), (None, 'paused'))
        self.assertIsNone(extraction.extract(worker, binding))

    def test_without_a_pause_extract_is_the_publish_step_of_extract_outcome(self):
        extraction = LioMemoryExtraction(None, None, None)
        seen = []
        extraction.extract_outcome = lambda worker, binding: seen.append(binding) or ('publish', 'candidate')
        self.assertEqual(extraction.extract(SimpleNamespace(), 'b'), 'publish')
        self.assertEqual(seen, ['b'])
        self.assertTrue(hasattr(local_lio_memory, '_record_hold'))



if __name__ == '__main__':
    unittest.main()
