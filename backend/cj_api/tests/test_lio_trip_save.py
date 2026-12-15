"""#2690: trip_save at the WritePort boundary. Real JourneyOps runs in lio_trip_save_pg.py."""
from dataclasses import replace
from datetime import date, datetime, timezone
import json
import unittest
from unittest.mock import Mock, call, patch

import psycopg

from cj_agent.draft import trip_scope_for
from cj_api.lio_harness import checks, context, intents
from cj_api.lio_harness.data import Draft, TurnRequest, TurnState, write_action
from cj_api.lio_harness.ports import perform
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import TableTools
from cj_api.lio_trip_save import TripSavePort
from cj_message.needs_binding import needs_scope_for
from cj_trip.domain import CommitUnknown, Denied
from cj_trip.journey import PendingProposal
from cj_trip.journey_ops import JourneyOps, WriteResult


class TripSaveTests(unittest.TestCase):
    def setUp(self):
        self.request = TurnRequest('run-abc123', 'owner-a', 'message-1', '保存', 'zh', date(2026, 12, 12))
        self.ops = [dict(op='wish_add', text='景山')]
        self.action = write_action(self.request, 'trip_save', '重发时的标签', 'trip:wishes', dict(ops=self.ops))
        self.key = 'trip-ops-' + self.action.key[:32]
        self.journey = Mock(scope=trip_scope_for(self.request.account), needs_scope=None)
        self.at = datetime(2026, 12, 12, tzinfo=timezone.utc)
        self.port = TripSavePort(self.request, self.journey, n=3, handles_as_of=self.at)
        self.original = WriteResult(self.key, 'proposed', proposal_ref='p-' + 'a' * 32, detail={'status': 'pending'},
                                    diff=({'kind': 'wish_add', 'item': 'secret-item', 'after': {'text': 'run-abc123'}},))
        self.journey.store.read_snapshot.return_value.proposals = (
            PendingProposal(self.original.proposal_ref, 0, self.ops, list(self.original.diff), self.at),)
        self.journey.query.return_value = self.original

    def test_lost_reply_only_queries_original_and_never_authorizes_a_save_claim(self):
        self.journey.query.side_effect = [None, self.original]
        self.journey.propose.side_effect = CommitUnknown()
        status = perform(self.port, self.action)
        self.journey.propose.assert_called_once_with(run_id=self.request.run_id, n=3, message_scope=self.request.account,
                                                     ops=self.ops, handles_as_of=self.at, action_id=self.key)
        self.assertEqual(self.journey.query.call_args_list, [call(self.key)] * 2)
        self.assertEqual(status.state, 'proposed')
        state = TurnState(writes=(status,))
        self.assertTrue(checks.write_claims(Draft('已保存。'), self.request, state, None, ()))
        built = context.assemble(self.request, state, Route(intents.GENERAL), TableTools().definitions())
        text = '\n'.join([*(s.text for s in built.sections), json.dumps(built.messages, ensure_ascii=False)])
        self.assertIn('想去清单', text)
        for private in (self.action.label, self.action.target, self.action.key[:12], self.original.proposal_ref,
                        'secret-item', self.request.run_id, self.request.account, '景山'):
            self.assertNotIn(private, text)

    def test_uncertain_writes_and_inconclusive_reads_stay_unknown(self):
        for reply in (None, TimeoutError(), psycopg.errors.ConnectionFailure(), WriteResult(self.key, 'saved'),
                      replace(self.original, action_id='another'), replace(self.original, proposal_ref=None),
                      replace(self.original, detail={}), replace(self.original, detail=dict(status='unrecognized'))):
            with self.subTest(reply=reply):
                self.journey.reset_mock()
                self.journey.propose.side_effect = TimeoutError()
                self.journey.query.side_effect = [None, reply]
                self.assertEqual(perform(self.port, self.action).state, 'submitted_unknown')
                self.journey.propose.assert_called_once()
                self.assertEqual(self.journey.query.call_args_list, [call(self.key)] * 2)

    def test_lookup_timeout_never_permits_propose(self):
        self.journey.query.side_effect = [TimeoutError(), None]
        self.assertEqual(perform(self.port, self.action).state, 'submitted_unknown')
        self.assertEqual(self.journey.query.call_args_list, [call(self.key)] * 2)
        self.journey.propose.assert_not_called()

    def test_existing_proposal_precedes_even_malformed_or_changed_payload(self):
        for decision, expected in (('pending', 'proposed'), ('accepted', 'done'), ('declined', 'failed')):
            self.journey.query.return_value = replace(self.original, detail={'status': decision})
            for payload in ('{', '{"ops":[]}', self.action.payload):
                status = perform(self.port, replace(self.action, payload=payload))
                self.assertEqual(status.state, expected)
                self.assertNotIn(self.action.label, status.label)
        self.assertEqual(self.journey.query.call_args_list, [call(self.key)] * 9)
        self.journey.propose.assert_not_called()

    def test_concurrent_winner_precedes_early_engine_refusal(self):
        self.journey.query.side_effect = [None, replace(self.original, detail={'status': 'accepted'})]
        self.journey.propose.return_value = WriteResult(self.key, 'not_saved', 'invalid')
        self.assertEqual(self.port.submit(self.action).state, 'done')
        self.journey.propose.assert_called_once()
        self.assertEqual(self.journey.query.call_args_list, [call(self.key)] * 2)

    def test_conflict_and_late_decisions_use_original_status_only(self):
        self.journey.propose.return_value = WriteResult(self.key, 'not_saved', 'id_reused')
        for decision, expected in (('pending', 'proposed'), ('accepted', 'done'), ('declined', 'failed'),
                                   ('expired', 'failed'), ('superseded', 'failed')):
            with self.subTest(decision=decision):
                self.journey.query.side_effect = [None, replace(self.original, detail={'status': decision})]
                status = self.port.submit(self.action)
                self.assertEqual(status.state, expected)
                self.assertEqual(bool(status.reason), expected == 'failed')
                self.assertNotIn(self.action.label, status.label)
                self.assertNotIn(decision, status.reason)
        self.assertEqual(self.journey.query.call_args_list, [call(self.key)] * 10)
        self.journey.query.side_effect = [None, None]
        self.assertEqual(self.port.submit(self.action).state, 'submitted_unknown')

    def test_mismatched_proposal_or_no_longer_live_is_not_evidence(self):
        self.journey.propose.return_value = replace(self.original, proposal_ref='another')
        self.journey.query.side_effect = [None, replace(self.original, detail={'status': 'accepted'}), self.original]
        self.assertEqual(self.port.submit(self.action).state, 'submitted_unknown')
        self.journey.store.read_snapshot.return_value.proposals = ()
        self.assertEqual(self.port.query(self.action).state, 'submitted_unknown')

    def test_scope_kind_target_and_message_are_checked_before_access(self):
        for other in (replace(self.request, account='owner-b'), replace(self.request, message_id='other')):
            foreign = write_action(other, 'trip_save', '', self.action.target, {})
            for method in (self.port.query, self.port.submit):
                with self.assertRaises(Denied):
                    method(foreign)
        for wrong in (replace(self.action, kind='memory_write'), replace(self.action, target='other')):
            with self.assertRaises(Denied):
                self.port.submit(wrong)
        with self.assertRaises(Denied):
            replace(self.port, request=replace(self.request, account='owner-b'))
        self.journey.needs_scope = needs_scope_for('owner-b')
        with self.assertRaises(Denied):
            replace(self.port)
        self.journey.query.assert_not_called()
        self.journey.propose.assert_not_called()

    def test_app_only_operations_are_refused_by_the_engine_before_a_transaction(self):
        store = Mock(scope=trip_scope_for(self.request.account))
        port = replace(self.port, journey=JourneyOps(store, key=b'k' * 32))
        for kind in ('fixed_item_remove', 'fixed_item_upsert'):
            action = write_action(self.request, 'trip_save', '', 'trip:fixed', {'ops': [{'op': kind}]})
            with patch.object(port.journey, 'query', return_value=None):
                self.assertEqual(port.submit(action).state, 'failed')
        store.repository.transaction.assert_not_called()

    def test_conflict_does_not_swallow_authorization_or_program_errors(self):
        self.journey.propose.return_value = WriteResult(self.key, 'not_saved', 'id_reused')
        for error in (Denied(), psycopg.errors.InsufficientPrivilege(), psycopg.errors.InvalidAuthorizationSpecification(),
                      RuntimeError()):
            self.journey.query.side_effect = [None, error]
            with self.assertRaises(type(error)):
                self.port.submit(self.action)

    def test_only_edit_trip_arguments_are_allowed_and_refusal_reason_is_in_words(self):
        self.journey.query.return_value = None
        bad = write_action(self.request, 'trip_save', '', 'trip', dict(ops=self.ops, confirmation='yes'))
        self.assertEqual(self.port.submit(bad).state, 'failed')
        self.journey.propose.assert_not_called()
        self.journey.propose.return_value = WriteResult(self.key, 'not_saved', 'protected')
        status = self.port.submit(self.action)
        self.assertEqual(status.state, 'failed')
        self.assertIn('固定', status.reason)
        self.assertEqual(self.journey.query.call_args_list,
                         [call('trip-ops-' + bad.key[:32]), call(self.key), call(self.key)])

    def test_first_turn_creates_an_undated_journey_before_proposing_and_saves_no_trip(self):
        """#2644: the container exists for the first travel turn; the Trip content stays a proposal."""
        order = Mock()
        order.attach_mock(self.journey.store.ensure, 'ensure')
        order.attach_mock(self.journey.propose, 'propose')
        self.journey.query.side_effect = [None, self.original]
        self.journey.propose.return_value = WriteResult(self.key, 'proposed', proposal_ref=self.original.proposal_ref)
        self.assertEqual(self.port.submit(self.action).state, 'proposed')
        self.assertEqual([c[0] for c in order.mock_calls], ['ensure', 'propose'])
        self.journey.store.ensure.assert_called_once_with(origin='auto', adopt_trip_id=None)

    def test_a_default_conversation_trip_is_adopted_as_the_apps_own_ensure_does(self):
        self.journey.query.side_effect = [None, self.original]
        self.journey.propose.return_value = WriteResult(self.key, 'proposed', proposal_ref=self.original.proposal_ref)
        with patch('cj_api.lio_trip_save.default_trip_id', return_value='trip-legacy'):
            self.port.submit(self.action)
        self.journey.store.ensure.assert_called_once_with(origin='auto', adopt_trip_id='trip-legacy')

    def test_replays_and_malformed_arguments_create_no_journey(self):
        self.port.submit(self.action)                       # an original record exists: a replay
        bad = write_action(self.request, 'trip_save', '', 'trip', dict(ops=self.ops, confirmation='yes'))
        self.journey.query.return_value = None
        self.port.submit(bad)
        self.journey.store.ensure.assert_not_called()


class PgSuiteRegistration(unittest.TestCase):
    def test_the_real_pg_checks_of_trip_save_are_a_registered_suite(self):
        """lio_trip_save_pg.py was only reachable by hand; CI runs the groups of scripts/pg_suites.py."""
        import sys
        from pathlib import Path
        scripts = str(Path(__file__).resolve().parents[3] / 'scripts')
        sys.path.insert(0, scripts)
        try:
            import pg_suites
        finally:
            sys.path.remove(scripts)
        self.assertIn('lio_trip_save', pg_suites.GROUPS)
        self.assertTrue((Path(pg_suites.ROOT) / 'backend/cj_api/tests/lio_trip_save_pg.py').exists())
