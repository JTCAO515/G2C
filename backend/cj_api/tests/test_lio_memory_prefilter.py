"""CJ_LIO_MEMORY_PREFILTER: one candidate query per timeline page instead of a projection per completed message."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from cj_api.lio_memory_routes import LioMemoryCards, memory_prefilter


def cards(read_present):
    return LioMemoryCards(collection=None, read_current=lambda *a: None, read_present=read_present)


class Prefilter(unittest.TestCase):
    def setUp(self):
        for key in ('CJ_LIO_MEMORY_PREFILTER', 'CJ_LIO_MEMORY_CONSENT_REQUIRED'):
            os.environ.pop(key, None)

    def test_default_off_projects_every_message_as_before(self):
        calls = []
        self.assertFalse(memory_prefilter())
        self.assertIsNone(cards(lambda c, t: calls.append(1) or frozenset()).present(SimpleNamespace(scope='s'), 'tok'))
        self.assertEqual(calls, [])

    def test_on_without_a_page_reader_projects_every_message(self):
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_PREFILTER': '1'}):
            self.assertIsNone(cards(None).present(SimpleNamespace(scope='s'), 'tok'))

    def test_on_asks_the_page_reader_once(self):
        seen = []
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_PREFILTER': '1'}):
            result = cards(lambda c, t: seen.append((c.scope, t)) or frozenset({'m1'})).present(SimpleNamespace(scope='s'), 'tok')
        self.assertEqual((result, seen), (frozenset({'m1'}), [('s', 'tok')]))

    def test_on_without_consent_shows_nothing_and_reads_nothing(self):
        seen = []
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_PREFILTER': '1', 'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}):
            self.assertEqual(cards(lambda c, t: seen.append(1)).present(SimpleNamespace(scope='s'), 'tok'), frozenset())
        self.assertEqual(seen, [])

    def test_switch_accepts_only_zero_or_one(self):
        for value in ('2', 'yes', ''):
            with self.subTest(value=value), mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_PREFILTER': value}), \
                    self.assertRaises(ValueError):
                memory_prefilter()


class Compose(unittest.TestCase):
    """The timeline only projects messages the page reader returned; the others get memory=None as projection would."""

    def run_timeline(self, present):
        from cj_api import lio_dialogue_routes as routes
        projected = []

        class Cards:
            def project(self, context, token, mid, run_id=None):
                projected.append(mid)
                return dict(tags=[mid]) if mid == 'with' else None

        memory = Cards()
        if present is not None:
            memory.present = lambda context, token: present
        items = [SimpleNamespace(message_id=m, run_id='r' + m, sequence=i, protocol=None) for i, m in enumerate(('with', 'without'))]
        page = SimpleNamespace(messages=items, conversation_id='c', generation=1, next_before=None, requires_new_lio=False)
        state = SimpleNamespace(status='completed', effects=())

        class Context:
            scope = 's'
            def lio_timeline(self, *a, **k):
                return page
            def with_lio_timeline_projection(self, run):
                return run()

        class Boundary:
            def with_history_context(self, token, project):
                return project(Context())

        resolve = lambda scope: SimpleNamespace(lio_timeline=lambda bindings: [(state, False)] * len(bindings))  # noqa: E731
        captured = {}
        binding = lambda scope, conversation, generation, mid, run_id, sequence: SimpleNamespace(run_id=run_id)  # noqa: E731
        with mock.patch.object(routes, 'Binding', side_effect=binding), mock.patch.object(routes, '_message', side_effect=lambda item, state, **kw: captured.setdefault(item.message_id, kw['memory'])), \
                mock.patch.object(routes, '_json', side_effect=lambda value: SimpleNamespace(body=b'{}')):
            routes._timeline(Boundary(), resolve, None, memory, 'tok', None, None)
        return projected, captured

    def test_without_a_page_reader_every_completed_message_is_projected(self):
        projected, memory = self.run_timeline(None)
        self.assertEqual(projected, ['with', 'without'])
        self.assertEqual(memory, {'with': {'tags': ['with']}, 'without': None})

    def test_with_a_page_reader_only_listed_messages_are_projected_and_the_result_is_the_same(self):
        projected, memory = self.run_timeline(frozenset({'with'}))
        self.assertEqual(projected, ['with'])
        self.assertEqual(memory, {'with': {'tags': ['with']}, 'without': None})


if __name__ == '__main__':
    unittest.main()
