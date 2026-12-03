"""A refused draft leaves one audit line naming which check refused it, never its message (Hong Kong v3 plan3, 2026-12-02)."""
import hashlib
from types import SimpleNamespace
import unittest

from cj_agent.draft import DraftRejected
from cj_agent.provider import ProviderFailed
from cj_agent.worker import RunWorker


def run(error):
    events = []

    def step(binding, call, **kwargs):
        raise error
    fake = SimpleNamespace(memory_run=None, _lio_active=False, lio_planning=None, place_sources=None,
                           drafts=SimpleNamespace(content_version='structured.3'), message_context=object(), _step=step,
                           runs=SimpleNamespace(snapshot=lambda binding: SimpleNamespace(sequence=1)),
                           _event=lambda binding, state, kind, value='', **kw: events.append((kind, value)) or state)
    binding = SimpleNamespace(run_id='run-draft-1')
    result = RunWorker._draft(fake, binding, SimpleNamespace(sequence=0), 'plan text', None)
    return result, events


class DraftOutcomeLog(unittest.TestCase):
    def test_the_reason_is_class_names_and_a_digest_never_the_message(self):
        message = 'value 故宫博物院 is not a planned place'
        try:
            try:
                raise ValueError(message)
            except ValueError as inner:
                raise DraftRejected(message) from inner
        except DraftRejected as caught:
            error = caught
        with self.assertLogs('cj_usage.audit', level='WARNING') as logs:
            (state, draft), events = run(error)
        self.assertIsNone(draft)
        self.assertEqual(events, [('draft_outcome', 'validation_failed')])            # the run event is unchanged
        line = '\n'.join(logs.output)
        digest = hashlib.sha256(message.encode()).hexdigest()[:12]
        self.assertIn('LIO_DRAFT_OUTCOME run_id=run-draft-1 outcome=validation_failed error=DraftRejected inner=ValueError '
                      'reason=' + digest, line)
        self.assertNotIn('故宫', line)

    def test_provider_failures_are_logged_the_same_way(self):
        with self.assertLogs('cj_usage.audit', level='WARNING') as logs:
            (_, draft), events = run(ProviderFailed('provider said no'))
        self.assertIsNone(draft)
        self.assertEqual(events, [('draft_outcome', 'provider_failed')])
        self.assertIn('outcome=provider_failed error=ProviderFailed inner=-', '\n'.join(logs.output))


if __name__ == '__main__':
    unittest.main()
