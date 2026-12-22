"""#2690: memory_write and memory_delete at the WritePort boundary."""
from dataclasses import replace
from datetime import date
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import psycopg

from cj_api.lio_harness import checks, context, failure, intents
from cj_api.lio_harness.data import Draft, TurnRequest, TurnState, WRITE_STATES, write_action
from cj_api.lio_harness.ports import perform
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import TableTools
import cj_api.lio_memory_write_port as port_module
from cj_api.lio_memory_write_port import MemoryWritePort
from cj_cleanup.postgres import (
    CommitUnknown as CleanupCommitUnknown,
    Unavailable as CleanupUnavailable,
)
from cj_memory.domain import (
    CommitUnknown as MemoryCommitUnknown,
    Conflict as MemoryConflict,
    InvalidInput as MemoryInvalidInput,
    Receipt,
    Unavailable as MemoryUnavailable,
)
from cj_memory.operation import OperationWithheld as MemoryOperationWithheld
from cj_memory.runtime import RuntimeUnknown
from cj_memory_jobs.codec import (
    CommitUnknown as JobCommitUnknown,
    Conflict as JobConflict,
    Unavailable as JobUnavailable,
)
from cj_memory_jobs.service import OperationWithheld as JobOperationWithheld
from cj_memory_management.service import ActionUnknown
from cj_memory_management.typed_guarded import NotApplied
from cj_message.domain import CommitUnknown as MessageCommitUnknown
from cj_strict_json import compact
from cj_trip.domain import CommitUnknown as TripCommitUnknown, Denied


def _receipt(operation_id, item_id='item-uuid-12345678', version=1, status='active', *,
             raw=None, input_sha256=None):
    digest = (input_sha256 if input_sha256 is not None
              else hashlib.sha256(raw if raw is not None else operation_id.encode()).hexdigest())
    return Receipt(operation_id, item_id, version, status, digest)


def _erasure_bytes(action_id, item_id='item-uuid-12345678', online_status='in_progress', stop_use='stopped', *,
                   operation_id=None, item_version=2, scope_epoch=5, steps=None, include_item_id=True):
    payload = dict(
        action_id=action_id,
        operation_id='memory-erasure-v1:' + 'a' * 64 if operation_id is None else operation_id,
        item_version=item_version,
        scope_epoch=scope_epoch,
        stop_use=stop_use,
        online_status=online_status,
        steps=[] if steps is None else steps,
    )
    if include_item_id:
        payload['item_id'] = item_id
    return compact(payload)


def _operational_error(sqlstate):
    err = psycopg.OperationalError('db error')
    err.sqlstate = sqlstate
    return err


class MemoryWritePortTests(unittest.TestCase):
    def setUp(self):
        self.request = TurnRequest('run-abc123', 'owner-a', 'message-1', '记住我不吃辣', 'zh', date(2026, 12, 22))
        self.item_id = '550e8400-e29b-41d4-a716-446655440000'
        self.source_id = 'manual-v1:' + 'b' * 64
        self.manual_payload = dict(
            item_id=self.item_id,
            subject='self',
            slot='diet.spicy',
            kind='preference',
            text='我不吃辣，秘密原文-run-abc123',
            extent='long_term',
            context_id=None,
            occurred_at='2026-12-22',
        )
        self.edit_payload = dict(
            version='MEMORY-MANAGEMENT-EDIT@1',
            operation='edit',
            item_id=self.item_id,
            expected_version=1,
            expected_source_version=1,
            text='我只吃微辣',
        )
        self.erasure_payload = dict(
            version='MEMORY-ERASURE@1',
            item_id=self.item_id,
            expected_version=1,
            derived_range='owned_trip_derived_scope',
        )
        self.stop_use_payload = dict(
            version='MEMORY-STOP-USE@1',
            operation='withdraw',
            item_id=self.item_id,
            expected_version=1,
            source_id=self.source_id,
            expected_source_version=1,
        )
        self.write_action = write_action(self.request, 'memory_write', '内部标签-' + self.item_id,
                                         'memory:diet.spicy', self.manual_payload)
        self.write_id = 'mem-write-' + self.write_action.key[:32]
        self.delete_action = write_action(self.request, 'memory_delete', '内部删除标签-' + self.item_id,
                                          'memory:diet.spicy', self.erasure_payload)
        self.delete_id = 'mem-del-' + self.delete_action.key[:32]

        self.memory = Mock(repository=SimpleNamespace(scope=self.request.account))
        self.management = Mock(repository=SimpleNamespace(scope=self.request.account))
        self.erasure = Mock(scope=self.request.account)
        self.memory.query.return_value = None
        self.management.query.return_value = None
        self.erasure.progress.return_value = None
        self.port = MemoryWritePort(self.request, memory=self.memory, management=self.management, erasure=self.erasure)

    def _scan_sections_and_claims(self, status, action, *, extra_secrets=()):
        self.assertIn(status.state, WRITE_STATES)
        self.assertLessEqual(len(status.label), 40)
        self.assertEqual(failure.masked(status.label), status.label)
        if status.state == 'failed':
            self.assertTrue(status.reason)
            self.assertLessEqual(len(status.reason), 80)
            self.assertEqual(failure.masked(status.reason), status.reason)
        else:
            self.assertEqual(status.reason, '')
        state = TurnState(writes=(status,))
        built = context.assemble(self.request, state, Route(intents.GENERAL), TableTools().definitions())
        self.assertEqual([s.number for s in built.sections], ['1', '2', '3', '4', '5a', '5', '6', '7'])
        # Scan all seven sections and wire messages (excluding user's own echoed message text).
        sections_text = '\n'.join(s.text for s in built.sections)
        wire_without_request_text = json.dumps(
            [m for m in built.messages if m.get('content') != self.request.text], ensure_ascii=False)
        for pattern in (checks._UUID, checks._HEX, checks._CODE):
            self.assertIsNone(pattern.search(status.label), f'pattern {pattern.pattern} matched in label')
            self.assertIsNone(pattern.search(status.reason), f'pattern {pattern.pattern} matched in reason')
        for haystack in (sections_text, wire_without_request_text):
            for secret in (
                self.request.run_id,
                self.request.message_id,
                self.request.account,
                action.label,
                action.target,
                action.key,
                action.key[:12],
                action.key[:32],
                self.write_id,
                self.delete_id,
                self.item_id,
                self.source_id,
                '我不吃辣，秘密原文-run-abc123',
                'mem-write-',
                'mem-del-',
                *extra_secrets,
            ):
                self.assertNotIn(secret, haystack)
            for pattern in (checks._UUID, checks._HEX):
                self.assertIsNone(pattern.search(haystack), f'pattern {pattern.pattern} matched in {haystack}')
        claim = '我已记下你的偏好。' if action.kind == 'memory_write' else '我已删除这条记忆。'
        problems = checks.write_claims(Draft(claim), self.request, state, Route(intents.GENERAL), ())
        self.assertEqual(bool(problems), status.state != 'done')

    def test_memory_write_lost_reply_queries_original_and_never_resubmits(self):
        saved = _receipt(self.write_id, self.item_id, version=1, status='active')
        self.memory.query.side_effect = [None, saved]
        self.memory.save_manual.side_effect = MemoryCommitUnknown('lost ack')
        status = perform(self.port, self.write_action)
        self.memory.save_manual.assert_called_once()
        sent = json.loads(self.memory.save_manual.call_args.args[0].decode('utf-8'))
        self.assertEqual(sent['operation_id'], self.write_id)
        self.assertEqual(self.memory.query.call_args_list, [call(self.write_id), call(self.write_id)])
        self.assertEqual(status.state, 'done')
        self._scan_sections_and_claims(status, self.write_action)

    def test_duplicate_submit_with_new_run_and_changed_or_malformed_payload_writes_once(self):
        store = {}

        def save(raw):
            doc = json.loads(raw.decode('utf-8'))
            self.assertNotIn(doc['operation_id'], store)
            saved = _receipt(doc['operation_id'], self.item_id, version=1, status='active', raw=raw)
            store[doc['operation_id']] = saved
            return saved

        self.memory.save_manual.side_effect = save
        self.memory.query.side_effect = lambda oid: store.get(oid)

        first = perform(self.port, self.write_action)
        retry_port = replace(self.port, request=replace(self.request, run_id='run-retry-2'))
        changed = write_action(retry_port.request, 'memory_write', '新标签', 'memory:diet.spicy',
                               dict(self.manual_payload, text='完全不同的内容'))
        malformed = replace(changed, payload='{broken-json')
        self.assertEqual(changed.key, self.write_action.key)
        self.assertEqual(first.state, 'done')
        self.assertEqual(perform(retry_port, changed), first)
        self.assertEqual(perform(retry_port, malformed), first)
        self.memory.save_manual.assert_called_once()
        self.management.apply.assert_not_called()

    def test_existing_edit_found_even_with_malformed_replay_payload(self):
        edited = _receipt(self.write_id, self.item_id, version=2, status='active')
        self.management.query.return_value = edited
        malformed = replace(self.write_action, payload='{')
        status = perform(self.port, malformed)
        self.assertEqual(status.state, 'done')
        self.memory.query.assert_called_once_with(self.write_id)
        self.management.query.assert_called_once_with(self.write_id)
        self.memory.save_manual.assert_not_called()
        self.management.apply.assert_not_called()

    def test_write_status_mapping_active_candidate_disabled_and_invalid(self):
        for status_text, expected in (('active', 'done'), ('candidate', 'proposed'),
                                      ('disabled', 'submitted_unknown'), ('withdrawn', 'submitted_unknown'),
                                      ('mystery', 'submitted_unknown')):
            with self.subTest(source='memory', status=status_text):
                self.memory.query.return_value = _receipt(self.write_id, self.item_id, 1, status_text)
                status = self.port.query(self.write_action)
                self.assertEqual(status.state, expected)
                self._scan_sections_and_claims(status, self.write_action)

        self.memory.query.return_value = None
        for status_text, expected in (('active', 'done'), ('disabled', 'done'), ('withdrawn', 'submitted_unknown')):
            with self.subTest(source='management', status=status_text):
                self.management.query.return_value = _receipt(self.write_id, self.item_id, 2, status_text)
                status = self.port.query(self.write_action)
                self.assertEqual(status.state, expected)
                self._scan_sections_and_claims(status, self.write_action)

    def test_commit_possible_and_uncertain_errors_always_report_unknown(self):
        class CustomPossible(Exception):
            commit_possible = True

        class ConflictPossible(MemoryConflict):
            commit_possible = True

        errors = (
            MemoryCommitUnknown('u'),
            JobCommitUnknown('u'),
            MessageCommitUnknown('u'),
            TripCommitUnknown('u'),
            CleanupCommitUnknown('u'),
            RuntimeUnknown('u'),
            ActionUnknown(self.write_id),
            MemoryOperationWithheld('precommit', self.write_id, True),
            JobOperationWithheld(self.write_id),
            CustomPossible('custom'),
            ConflictPossible('conflict but maybe committed'),
            TimeoutError('timeout'),
            ConnectionResetError('reset'),
            _operational_error(None),
            _operational_error('08006'),
            _operational_error('55P03'),
            _operational_error('57014'),
            _operational_error('57P01'),
            _operational_error('57P02'),
        )
        for error in errors:
            with self.subTest(error=repr(error)):
                self.memory.reset_mock()
                self.memory.query.return_value = None
                self.memory.save_manual.side_effect = error
                status = perform(self.port, self.write_action)
                self.assertEqual(status.state, 'submitted_unknown')
                self.memory.save_manual.assert_called_once()
                self.assertEqual(self.memory.query.call_args_list, [call(self.write_id), call(self.write_id)])
                self._scan_sections_and_claims(status, self.write_action)

    def test_lookup_failure_never_permits_write_or_delete(self):
        for err in (TimeoutError(), MemoryUnavailable('db down'), CleanupUnavailable('cleanup down'),
                    MemoryOperationWithheld('tx', None, True), _operational_error('08006')):
            with self.subTest(kind='memory_write', err=repr(err)):
                self.memory.reset_mock()
                self.memory.query.side_effect = err
                self.assertEqual(perform(self.port, self.write_action).state, 'submitted_unknown')
                self.memory.save_manual.assert_not_called()
            with self.subTest(kind='memory_delete', err=repr(err)):
                self.erasure.reset_mock()
                self.erasure.progress.side_effect = err
                self.assertEqual(perform(self.port, self.delete_action).state, 'submitted_unknown')
                self.erasure.delete.assert_not_called()

    def test_conflicting_action_key_reads_original_winner_and_missing_stays_unknown(self):
        winner = _receipt(self.write_id, self.item_id, 1, 'candidate')
        for error in (MemoryConflict('operation bytes differ'), MemoryConflict('action bytes differ'),
                      JobConflict('original delete action bytes differ')):
            with self.subTest(error=str(error), found=True):
                self.memory.reset_mock()
                self.memory.query.side_effect = [None, winner]
                self.memory.save_manual.side_effect = error
                self.assertEqual(self.port.submit(self.write_action).state, 'proposed')
                self.assertEqual(self.memory.query.call_args_list, [call(self.write_id)] * 2)
            with self.subTest(error=str(error), found=False):
                self.memory.reset_mock()
                self.memory.query.side_effect = [None, None]
                self.memory.save_manual.side_effect = error
                self.assertEqual(self.port.submit(self.write_action).state, 'submitted_unknown')

    def test_slot_conflict_unavailable_and_not_applied_map_to_failed_without_leaking(self):
        self.memory.save_manual.side_effect = MemoryConflict('item or canonical slot exists; ' + self.item_id)
        status = self.port.submit(self.write_action)
        self.assertEqual(status.state, 'failed')
        self._scan_sections_and_claims(status, self.write_action)

        # Concurrent winner still overrides a non-bytes conflict.
        self.memory.query.side_effect = [None, _receipt(self.write_id, self.item_id, 1, 'active')]
        self.assertEqual(self.port.submit(self.write_action).state, 'done')

        self.memory.query.side_effect = None
        self.memory.query.return_value = None
        self.memory.save_manual.side_effect = MemoryUnavailable('secret-source-' + self.item_id)
        status = self.port.submit(self.write_action)
        self.assertEqual(status.state, 'failed')
        self._scan_sections_and_claims(status, self.write_action, extra_secrets=('secret-source-',))

        for cause, expected in (
            (MemoryConflict('version changed'), 'failed'),
            (MemoryInvalidInput('bad input'), 'failed'),
            (MemoryUnavailable('unavailable'), 'failed'),
            (JobUnavailable('unavailable'), 'failed'),
            (CleanupUnavailable('unavailable'), 'failed'),
            (MemoryOperationWithheld('late', self.write_id, True), 'submitted_unknown'),
            (CleanupCommitUnknown('cleanup unknown'), 'submitted_unknown'),
            (RuntimeUnknown('runtime unknown'), 'submitted_unknown'),
        ):
            with self.subTest(cause=repr(cause), winner=False):
                self.memory.reset_mock()
                self.memory.query.side_effect = None
                self.memory.query.return_value = None
                self.memory.save_manual.side_effect = NotApplied(cause)
                status = self.port.submit(self.write_action)
                self.assertEqual(status.state, expected)
                self._scan_sections_and_claims(status, self.write_action)

        # P1-1: NotApplied must re-read the original action_id and honor a concurrent winner or id-conflict fallback.
        winner = _receipt(self.write_id, self.item_id, 1, 'candidate')
        for cause in (
            MemoryConflict('action bytes differ'),
            JobConflict('original delete action bytes differ'),
        ):
            with self.subTest(cause=repr(cause), winner=True):
                self.memory.reset_mock()
                self.memory.query.side_effect = [None, winner]
                self.memory.save_manual.side_effect = NotApplied(cause)
                status = self.port.submit(self.write_action)
                self.assertEqual(status.state, 'proposed')
                self.assertEqual(self.memory.query.call_args_list, [call(self.write_id)] * 2)
                self._scan_sections_and_claims(status, self.write_action)
            with self.subTest(cause=repr(cause), winner=False):
                self.memory.reset_mock()
                self.memory.query.side_effect = [None, None]
                self.memory.save_manual.side_effect = NotApplied(cause)
                status = self.port.submit(self.write_action)
                self.assertEqual(status.state, 'submitted_unknown')
                self.assertEqual(self.memory.query.call_args_list, [call(self.write_id)] * 2)
                self._scan_sections_and_claims(status, self.write_action)

        active_winner = _receipt(self.write_id, self.item_id, 1, 'active')
        for cause in (
            MemoryConflict('item version changed'),
            MemoryInvalidInput('bad input'),
            MemoryUnavailable('unavailable'),
            JobUnavailable('unavailable'),
            CleanupUnavailable('unavailable'),
        ):
            with self.subTest(cause=repr(cause), winner=True):
                self.memory.reset_mock()
                self.memory.query.side_effect = [None, active_winner]
                self.memory.save_manual.side_effect = NotApplied(cause)
                status = self.port.submit(self.write_action)
                self.assertEqual(status.state, 'done')
                self.assertEqual(self.memory.query.call_args_list, [call(self.write_id)] * 2)
                self._scan_sections_and_claims(status, self.write_action)

        # Management edit path: NotApplied(Conflict('action bytes differ')) also re-reads and prefers winner.
        edit_action = write_action(self.request, 'memory_write', '修改', 'memory:diet.spicy', self.edit_payload)
        edit_id = 'mem-write-' + edit_action.key[:32]
        edit_winner = _receipt(edit_id, self.item_id, 2, 'active')
        self.memory.reset_mock()
        self.memory.query.side_effect = None
        self.memory.query.return_value = None
        self.management.reset_mock()
        self.management.query.side_effect = [None, edit_winner]
        self.management.apply.side_effect = NotApplied(MemoryConflict('action bytes differ'))
        self.assertEqual(self.port.submit(edit_action).state, 'done')
        self.assertEqual(self.management.query.call_args_list, [call(edit_id)] * 2)
        self.management.query.side_effect = [None, None]
        self.assertEqual(self.port.submit(edit_action).state, 'submitted_unknown')

        # Authorization error during NotApplied conflict re-read propagates unchanged.
        self.management.query.side_effect = None
        self.management.query.return_value = None
        self.memory.query.side_effect = [None, Denied('revoked during reread')]
        self.memory.save_manual.side_effect = NotApplied(MemoryConflict('action bytes differ'))
        with self.assertRaises(Denied):
            self.port.submit(self.write_action)

    def test_authorization_and_program_errors_propagate_including_after_conflict(self):
        for err in (Denied('denied'), psycopg.errors.InsufficientPrivilege(),
                    psycopg.errors.InvalidAuthorizationSpecification(), _operational_error('42501'),
                    MemoryOperationWithheld('entry', self.write_id, False), RuntimeError('boom')):
            with self.subTest(stage='write', err=repr(err)):
                self.memory.query.side_effect = None
                self.memory.query.return_value = None
                self.memory.save_manual.side_effect = err
                with self.assertRaises(type(err)):
                    self.port.submit(self.write_action)
            with self.subTest(stage='conflict_reread', err=repr(err)):
                self.memory.save_manual.side_effect = MemoryConflict('operation bytes differ')
                self.memory.query.side_effect = [None, err]
                with self.assertRaises(type(err)):
                    self.port.submit(self.write_action)
        self.memory.query.side_effect = None
        self.memory.query.return_value = None
        self.memory.save_manual.side_effect = NotApplied(Denied('revoked'))
        with self.assertRaises(Denied):
            self.port.submit(self.write_action)

    def test_delete_erasure_statuses_idempotency_and_lost_reply_recovery(self):
        for online_status, expected in (
            ('complete', 'done'),
            ('pending', 'stopping'),
            ('awaiting_revocation', 'stopping'),
            ('in_progress', 'stopping'),
            ('unknown', 'stopping'),
            ('blocked', 'stopping'),
            ('failed', 'stopping'),
            ('weird', 'submitted_unknown'),
        ):
            with self.subTest(online_status=online_status):
                self.erasure.reset_mock()
                raw = _erasure_bytes(self.delete_id, self.item_id, online_status)
                self.erasure.progress.side_effect = [None, raw]
                self.erasure.delete.return_value = raw
                status = self.port.submit(self.delete_action)
                self.assertEqual(status.state, expected)
                self._scan_sections_and_claims(status, self.delete_action)

        # Lost reply after erasure recorded: perform() queries once and never deletes again.
        self.erasure.reset_mock()
        stored = _erasure_bytes(self.delete_id, self.item_id, 'in_progress')
        self.erasure.progress.side_effect = [None, stored]
        self.erasure.delete.side_effect = JobOperationWithheld(self.delete_id)
        status = perform(self.port, self.delete_action)
        self.assertEqual(status.state, 'stopping')
        self.erasure.delete.assert_called_once()
        self.assertEqual(self.erasure.progress.call_args_list, [call(self.delete_id), call(self.delete_id)])

        # Replay with new run_id and changed payload returns original result with zero extra deletes.
        self.erasure.reset_mock()
        self.erasure.progress.side_effect = None
        self.erasure.progress.return_value = _erasure_bytes(self.delete_id, self.item_id, 'complete')
        retry_port = replace(self.port, request=replace(self.request, run_id='run-del-2'))
        changed = write_action(retry_port.request, 'memory_delete', '别的标签', 'memory:diet.spicy', {'broken': True})
        self.assertEqual(perform(retry_port, changed).state, 'done')
        self.erasure.delete.assert_not_called()

        # Corrupt / mismatched erasure response stays submitted_unknown.
        for bad in (
            b'not-json',
            'not-bytes',
            _erasure_bytes('other-id', self.item_id, 'complete'),
            _erasure_bytes(self.delete_id, self.item_id, 'complete', stop_use='active'),
            _erasure_bytes(self.delete_id, '', 'complete'),
            _erasure_bytes(self.delete_id, self.item_id, 'complete', operation_id=''),
            _erasure_bytes(self.delete_id, self.item_id, 'complete', item_version=0),
            _erasure_bytes(self.delete_id, self.item_id, 'complete', scope_epoch=-1),
            _erasure_bytes(self.delete_id, self.item_id, 'complete', scope_epoch=True),
            _erasure_bytes(self.delete_id, self.item_id, 'complete',
                           steps=[{'target': 'business/message', 'state': 'confirmed'},
                                  {'target': 'checkpoints/run', 'state': 'pending'}]),
            _erasure_bytes(self.delete_id, self.item_id, 'complete', steps=[{'target': 'business/message'}]),
            compact(dict(action_id=self.delete_id, operation_id='memory-erasure-v1:' + 'a' * 64,
                         item_version=2, scope_epoch=5, stop_use='stopped', online_status='complete', steps='bad')),
        ):
            with self.subTest(bad=bad):
                self.erasure.progress.return_value = bad
                self.assertEqual(self.port.query(self.delete_action).state, 'submitted_unknown')

        # Real ErasureService.progress() format omits item_id (from cj_memory_erasure_fence).
        all_confirmed = [
            {'target': 'business/message', 'state': 'confirmed'},
            {'target': 'checkpoints/run', 'state': 'confirmed'},
        ]
        self.erasure.progress.return_value = _erasure_bytes(
            self.delete_id, online_status='complete', include_item_id=False, steps=all_confirmed)
        self.assertEqual(self.port.query(self.delete_action).state, 'done')
        self.erasure.progress.return_value = _erasure_bytes(
            self.delete_id, online_status='in_progress', include_item_id=False,
            steps=[{'target': 'business/message', 'state': 'in_progress'}])
        self.assertEqual(self.port.query(self.delete_action).state, 'stopping')

        # Erasure delete() returns item_id; progress() readback without item_id still checks operation/version/epoch.
        self.erasure.reset_mock()
        self.erasure.delete.side_effect = None
        self.erasure.delete.return_value = _erasure_bytes(self.delete_id, self.item_id, 'in_progress')
        self.erasure.progress.side_effect = [
            None,
            _erasure_bytes(self.delete_id, online_status='complete', include_item_id=False, steps=all_confirmed),
        ]
        self.assertEqual(self.port.submit(self.delete_action).state, 'done')

        # Erasure delete() itself still requires item_id.
        self.erasure.reset_mock()
        self.erasure.delete.side_effect = None
        self.erasure.delete.return_value = _erasure_bytes(self.delete_id, online_status='complete',
                                                          include_item_id=False, steps=all_confirmed)
        self.erasure.progress.side_effect = [None]
        self.assertEqual(self.port.submit(self.delete_action).state, 'submitted_unknown')

    def test_delete_stop_use_is_stopping_never_done_and_idempotent(self):
        stop_action = write_action(self.request, 'memory_delete', '停用', 'memory:diet.spicy', self.stop_use_payload)
        stop_id = 'mem-del-' + stop_action.key[:32]
        _, stop_raw = port_module._prepare_delete(stop_action.payload, stop_id)
        withdrawn = _receipt(stop_id, self.item_id, 2, 'withdrawn', raw=stop_raw)
        self.management.query.side_effect = [None, withdrawn]
        self.management.apply.return_value = withdrawn
        status = perform(self.port, stop_action)
        self.assertEqual(status.state, 'stopping')
        sent = json.loads(self.management.apply.call_args.args[0].decode('utf-8'))
        self.assertEqual(sent['action_id'], stop_id)
        self._scan_sections_and_claims(status, stop_action)

        # Replay reads the existing stop-use receipt without calling apply again.
        self.management.query.side_effect = None
        self.management.query.return_value = withdrawn
        self.assertEqual(perform(self.port, replace(stop_action, payload='{')).state, 'stopping')
        self.management.apply.assert_called_once()

        # Unexpected status on stop-use never claims done.
        self.management.query.return_value = _receipt(stop_id, self.item_id, 2, 'active')
        self.assertEqual(self.port.query(stop_action).state, 'submitted_unknown')

    def test_edit_uses_management_and_writes_disabled_item_as_done(self):
        edit_action = write_action(self.request, 'memory_write', '修改', 'memory:diet.spicy', self.edit_payload)
        edit_id = 'mem-write-' + edit_action.key[:32]
        _, edit_raw = port_module._prepare_write(edit_action.payload, edit_id)
        receipt = _receipt(edit_id, self.item_id, 2, 'disabled', raw=edit_raw)
        self.management.query.side_effect = [None, receipt]
        self.management.apply.return_value = receipt
        status = perform(self.port, edit_action)
        self.assertEqual(status.state, 'done')
        sent = json.loads(self.management.apply.call_args.args[0].decode('utf-8'))
        self.assertEqual(sent['action_id'], edit_id)
        self.memory.save_manual.assert_not_called()
        self._scan_sections_and_claims(status, edit_action)

    def test_mismatched_receipt_or_missing_post_write_readback_is_unknown(self):
        _, write_raw = port_module._prepare_write(self.write_action.payload, self.write_id)
        valid_receipt = _receipt(self.write_id, self.item_id, 1, 'active', raw=write_raw)
        self.memory.save_manual.return_value = _receipt('wrong-id', self.item_id, 1, 'active', raw=write_raw)
        self.assertEqual(self.port.submit(self.write_action).state, 'submitted_unknown')
        # Invalid or mismatched input_sha256 from writer -> submitted_unknown without accepting write.
        for bad_sha in ('not-hex', 'A' * 64, '0' * 64, None):
            with self.subTest(bad_sha=bad_sha):
                self.memory.query.side_effect = [None]
                self.memory.save_manual.return_value = _receipt(
                    self.write_id, self.item_id, 1, 'active', input_sha256=bad_sha)
                self.assertEqual(self.port.submit(self.write_action).state, 'submitted_unknown')
        # Pure query rejects malformed input_sha256.
        self.memory.query.side_effect = None
        for bad_sha in ('not-hex', 'A' * 64, ''):
            self.memory.query.return_value = _receipt(self.write_id, self.item_id, 1, 'active', input_sha256=bad_sha)
            self.assertEqual(self.port.query(self.write_action).state, 'submitted_unknown')
        self.memory.save_manual.return_value = valid_receipt
        # Post-write read returns None (lag/disappeared row) -> submitted_unknown, never None.
        self.memory.query.side_effect = [None, None]
        status = self.port.submit(self.write_action)
        self.assertIsNotNone(status)
        self.assertEqual(status.state, 'submitted_unknown')
        # Post-write read disagrees on version or input_sha256 -> submitted_unknown.
        self.memory.query.side_effect = [None, _receipt(self.write_id, self.item_id, 2, 'active', raw=write_raw)]
        self.assertEqual(self.port.submit(self.write_action).state, 'submitted_unknown')
        self.memory.query.side_effect = [None, _receipt(self.write_id, self.item_id, 1, 'active',
                                                         input_sha256='0' * 64)]
        self.assertEqual(self.port.submit(self.write_action).state, 'submitted_unknown')
        # Erasure post-write read disagrees on item_id / operation_id / item_version / scope_epoch -> submitted_unknown.
        self.erasure.delete.return_value = _erasure_bytes(self.delete_id, self.item_id, 'in_progress')
        for bad_readback in (
            _erasure_bytes(self.delete_id, 'other-item', 'in_progress'),
            _erasure_bytes(self.delete_id, self.item_id, 'in_progress', operation_id='memory-erasure-v1:' + 'f' * 64),
            _erasure_bytes(self.delete_id, self.item_id, 'in_progress', item_version=3),
            _erasure_bytes(self.delete_id, self.item_id, 'in_progress', scope_epoch=6),
        ):
            with self.subTest(bad_readback=bad_readback):
                self.erasure.progress.side_effect = [None, bad_readback]
                self.assertEqual(self.port.submit(self.delete_action).state, 'submitted_unknown')

    def test_cross_account_message_kind_target_and_scope_are_denied_before_access(self):
        with self.assertRaises(Denied):
            replace(self.port, request=replace(self.request, account='owner-b'))
        with self.assertRaises(Denied):
            replace(self.port, request=replace(self.request, account=''))
        for bad_message_id in ('', '   ', None):
            with self.subTest(bad_message_id=bad_message_id):
                with self.assertRaises(Denied):
                    replace(self.port, request=replace(self.request, message_id=bad_message_id))
        with self.assertRaises(Denied):
            MemoryWritePort(self.request, memory=Mock(repository=SimpleNamespace(scope='owner-b')))
        with self.assertRaises(Denied):
            MemoryWritePort(self.request, management=Mock(repository=SimpleNamespace(scope='owner-b')))
        with self.assertRaises(Denied):
            MemoryWritePort(self.request, erasure=Mock(scope='owner-b'))

        for other in (replace(self.request, account='owner-b'), replace(self.request, message_id='message-2')):
            for kind in ('memory_write', 'memory_delete'):
                foreign = write_action(other, kind, '', 'memory:diet.spicy', {})
                for method in (self.port.submit, self.port.query, self.port.existing):
                    with self.assertRaises(Denied):
                        method(foreign)

        for wrong in (
            replace(self.write_action, kind='trip_save'),
            replace(self.write_action, target='trip:day-1'),
            replace(self.write_action, target='memory:'),
            replace(self.write_action, target='memory:   '),
            replace(self.write_action, target='memory:a\0b'),
            replace(self.write_action, key='0' * 64),
            replace(self.write_action, target='memory:' + 'x' * 4096),
        ):
            with self.assertRaises(Denied):
                self.port.submit(wrong)
        # Same message and target, different kind -> distinct key and action_id prefix.
        self.assertNotEqual(self.write_action.key, self.delete_action.key)
        self.assertTrue(self.write_id.startswith('mem-write-'))
        self.assertTrue(self.delete_id.startswith('mem-del-'))
        self.memory.query.assert_not_called()
        self.memory.save_manual.assert_not_called()
        self.management.query.assert_not_called()
        self.management.apply.assert_not_called()
        self.erasure.progress.assert_not_called()
        self.erasure.delete.assert_not_called()

    def test_invalid_payloads_and_unmounted_backends_fail_without_writing(self):
        bad_writes = (
            '{not-json',
            '[]',
            '{"item_id":"a","item_id":"b"}',
            json.dumps(dict(self.manual_payload, operation_id='forged')),
            json.dumps(dict(self.manual_payload, action_id='forged')),
            json.dumps(dict(self.manual_payload, source_id='forged')),
            json.dumps(dict(self.manual_payload, source_version=1)),
            json.dumps(dict(self.manual_payload, operation='pause')),
            json.dumps(dict(self.manual_payload, version='MEMORY-manual.2')),
            json.dumps(dict(self.edit_payload, version='wrong')),
            json.dumps(dict(self.manual_payload, kind='bad')),
            json.dumps(dict(self.manual_payload, text='   ')),
            json.dumps(dict(self.manual_payload, extra=1)),
            '{"a":NaN}',
            'x' * 33000,
        )
        for payload in bad_writes:
            with self.subTest(payload=payload[:40]):
                status = self.port.submit(replace(self.write_action, payload=payload))
                self.assertEqual(status.state, 'failed')
                self._scan_sections_and_claims(status, self.write_action)

        bad_deletes = (
            '{not-json',
            json.dumps(dict(self.erasure_payload, action_id='forged')),
            json.dumps(dict(self.erasure_payload, derived_range='account')),
            json.dumps(dict(self.stop_use_payload, version='MEMORY-STOP-USE@2')),
            json.dumps(dict(self.stop_use_payload, operation='pause')),
            json.dumps(dict(unknown=True)),
        )
        for payload in bad_deletes:
            with self.subTest(payload=payload[:40]):
                status = self.port.submit(replace(self.delete_action, payload=payload))
                self.assertEqual(status.state, 'failed')
                self._scan_sections_and_claims(status, self.delete_action)

        self.memory.save_manual.assert_not_called()
        self.management.apply.assert_not_called()
        self.erasure.delete.assert_not_called()

        # compact() RecursionError maps cleanly to failed without writing.
        with patch.object(port_module, 'compact', side_effect=RecursionError('too deep')):
            self.assertEqual(self.port.submit(self.write_action).state, 'failed')
            self.assertEqual(self.port.submit(self.delete_action).state, 'failed')
        self.memory.save_manual.assert_not_called()
        self.management.apply.assert_not_called()
        self.erasure.delete.assert_not_called()

        # Unmounted backends fail cleanly without writing; query returns submitted_unknown.
        empty_port = MemoryWritePort(self.request)
        self.assertEqual(empty_port.submit(self.write_action).state, 'failed')
        self.assertEqual(empty_port.submit(self.delete_action).state, 'failed')
        self.assertEqual(empty_port.query(self.write_action).state, 'submitted_unknown')
        self.assertEqual(empty_port.query(self.delete_action).state, 'submitted_unknown')

        write_only = MemoryWritePort(self.request, memory=self.memory)
        self.assertEqual(write_only.submit(replace(self.write_action, payload=json.dumps(self.edit_payload))).state, 'failed')
        self.assertEqual(write_only.submit(self.delete_action).state, 'failed')
        stop_action = write_action(self.request, 'memory_delete', '', 'memory:diet.spicy', self.stop_use_payload)
        self.assertEqual(write_only.submit(stop_action).state, 'failed')
        self.memory.save_manual.assert_not_called()

        # Erasure-only port fails stop-use payload, and management-only port fails erasure payload.
        delete_only = MemoryWritePort(self.request, erasure=self.erasure)
        self.assertEqual(delete_only.submit(stop_action).state, 'failed')
        self.assertEqual(delete_only.submit(self.write_action).state, 'failed')
        self.erasure.delete.assert_not_called()

    def test_module_loaded_from_current_worktree(self):
        expected = Path(__file__).resolve().parents[1] / 'lio_memory_write_port.py'
        self.assertEqual(Path(port_module.__file__).resolve(), expected)
