"""#2718: a typed management/stop-use action that certainly did not apply is a failed outcome, not an unknown one."""
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from cj_api.memory_boundary import MemoryAccessBlocked
from cj_auth.interfaces import AdmissionStatus, AdmissionReason
from cj_memory.domain import CommitUnknown, Conflict, InvalidInput, Unavailable
from cj_memory.operation import OperationWithheld
from cj_memory.typed_api import failure_fields
from cj_memory_management import typed_guarded as tg
from cj_memory_management.typed import TypedEdit
from cj_message.auth_boundary import IdentityChanged
from cj_run.core import Denied as ContextDenied
from psycopg import OperationalError


def blocked(status=AdmissionStatus.DENIED, reason=None):
    return MemoryAccessBlocked(SimpleNamespace(status=status, reason=reason))


class Fields(unittest.TestCase):
    def test_not_applied_is_failed_with_the_cause_mapping(self):
        n = tg.NotApplied
        self.assertEqual(failure_fields(True, n(Unavailable('x'))), (503, 'MEMORY_UNAVAILABLE', 'dependency', 'failed', 'retry_safe_read'))
        self.assertEqual(failure_fields(True, n(OperationalError('x'))), (503, 'MEMORY_UNAVAILABLE', 'dependency', 'failed', 'retry_safe_read'))
        self.assertEqual(failure_fields(True, n(OperationWithheld('entry'))), (503, 'MEMORY_UNAVAILABLE', 'dependency', 'failed', 'retry_safe_read'))
        self.assertEqual(failure_fields(True, n(ContextDenied('current travel context changed')))[:4], (409, 'MEMORY_CONFLICT', 'conflict', 'failed'))
        self.assertEqual(failure_fields(True, n(IdentityChanged('admit')))[:4], (403, 'ACCESS_DENIED', 'access', 'failed'))
        self.assertEqual(failure_fields(True, n(Conflict('x')))[:4], (409, 'MEMORY_CONFLICT', 'conflict', 'failed'))
        self.assertEqual(failure_fields(True, n(InvalidInput('x')))[:4], (400, 'INVALID_INPUT', 'input', 'failed'))
        self.assertEqual(failure_fields(True, n(blocked()))[:4], (403, 'ACCESS_DENIED', 'access', 'failed'))
        self.assertEqual(failure_fields(True, n(blocked(AdmissionStatus.UNKNOWN)))[:4], (503, 'ACCESS_UNKNOWN', 'access', 'failed'))

    def test_everything_else_keeps_the_old_mapping(self):
        self.assertEqual(failure_fields(True, Unavailable('x')), (503, 'MEMORY_OUTCOME_UNKNOWN', 'dependency', 'unknown', 'reconcile_original'))
        self.assertEqual(failure_fields(True, OperationWithheld('return', 'a', True))[3], 'unknown')
        self.assertEqual(failure_fields(True, CommitUnknown('x'))[3], 'unknown')
        self.assertEqual(failure_fields(False, Unavailable('x')), (503, 'MEMORY_UNAVAILABLE', 'dependency', 'unknown', 'retry_safe_read'))
        self.assertEqual(failure_fields(True, blocked(AdmissionStatus.UNKNOWN))[3], 'unknown')
        self.assertEqual(failure_fields(True, blocked(reason=AdmissionReason.IDENTITY_INVALID))[0], 401)
        self.assertEqual(failure_fields(True, Conflict('x'))[0], 409)
        self.assertEqual(failure_fields(False, InvalidInput('x'))[3], 'unknown')


class Execute(unittest.TestCase):
    """typed_guarded.execute decides 'certainly not applied' only from where the failure happened."""

    def run_execute(self, *, operation, lease_close=None, edit=True, probe=lambda: b'0', report=True, call=None):
        action = object.__new__(TypedEdit)
        action.__dict__.update(action_id='act', context={'k': 'v'} if edit else None)

        class Service:
            calls = []

            def __init__(self, repository, *, manual_policy=None, lifecycle_adapter=None):
                self.adapter = lifecycle_adapter

            def with_operation(self, guard, fn):
                if self.adapter is None:
                    return probe()
                return operation()

        @contextmanager
        def hold_current(context):
            yield SimpleNamespace(context=context, check=lambda: None)
            if lease_close is not None:
                raise lease_close

        repository = SimpleNamespace(scope='s')
        authority = SimpleNamespace(repository=SimpleNamespace(scope='s'), hold_current=hold_current)
        with patch.object(tg, 'parse_action', lambda raw: action), patch.object(tg, 'GuardedService', Service):
            run = lambda: tg.execute(repository, None, None, authority, b'raw', lambda value: value,
                                     **(dict(report_not_applied=True) if report else {}))
            return run() if call is None else call(run)

    def test_success_is_unchanged(self):
        self.assertEqual(self.run_execute(operation=lambda: b'{}'), b'{}')

    def test_a_failure_inside_the_operation_without_a_possible_commit_is_not_applied(self):
        for error in (Unavailable('x'), OperationalError('x'), OperationWithheld('entry'), Conflict('x')):
            with self.subTest(error=type(error).__name__), self.assertRaises(tg.NotApplied) as raised:
                def fail(error=error):
                    raise error
                self.run_execute(operation=fail)
            self.assertIs(raised.exception.cause, error)

    def test_a_possible_or_unknown_commit_stays_unknown(self):
        for error in (OperationWithheld('return', 'act', True), CommitUnknown('x')):
            with self.subTest(error=type(error).__name__), self.assertRaises(type(error)):
                def fail(error=error):
                    raise error
                self.run_execute(operation=fail)

    def test_a_failure_after_the_operation_returned_stays_unknown(self):
        # The travel lease's closing check runs after the action committed.
        for error in (ContextDenied('changed'), IdentityChanged('return'), Unavailable('x')):
            with self.subTest(error=type(error).__name__), self.assertRaises(OperationWithheld) as raised:
                self.run_execute(operation=lambda: b'{}', lease_close=error)
            self.assertTrue(raised.exception.commit_possible)
            self.assertEqual(failure_fields(True, raised.exception)[3], 'unknown')

    def test_a_failed_probe_or_an_action_stored_before_stays_unknown(self):
        # Review N1: only a probe that showed this action ID absent makes a failure certain; an earlier request with
        # the same ID may have applied it.
        def probe():
            raise Unavailable('probe')
        with self.assertRaises(Unavailable) as raised:
            self.run_execute(operation=lambda: b'{}', probe=probe)
        self.assertEqual(failure_fields(True, raised.exception)[3], 'unknown')
        with self.assertRaises(Unavailable) as raised:
            def fail():
                raise Unavailable('x')
            self.run_execute(operation=fail, probe=lambda: b'1')
        self.assertEqual(failure_fields(True, raised.exception)[3], 'unknown')

    def test_other_callers_see_the_original_errors(self):
        # Review B1: runtime stop-use (cj_api.runtime_memory_stop) maps the original classes; nothing is wrapped there.
        for error in (Unavailable('x'), Conflict('x'), OperationWithheld('entry'), ContextDenied('x')):
            with self.subTest(error=type(error).__name__), self.assertRaises(type(error)):
                def fail(error=error):
                    raise error
                self.run_execute(operation=fail, report=False)
        with self.assertRaises(ContextDenied):
            self.run_execute(operation=lambda: b'{}', lease_close=ContextDenied('changed'), report=False)

    def test_runtime_stop_use_keeps_its_native_mapping(self):
        from cj_api.runtime_memory_stop import NativeMemoryStop
        from runtime_adapter.contract import Unavailable as RuntimeUnavailable
        for error, code in ((Conflict('x'), 'NATIVE_STOP_USE_ORIGINAL_UNAVAILABLE'),
                            (Unavailable('x'), 'NATIVE_STOP_USE_ORIGINAL_UNAVAILABLE'),
                            (OperationWithheld('entry'), 'NATIVE_STOP_USE_ACK_UNCERTAIN_QUERY_ONLY')):
            def fail(error=error):
                raise error
            with self.subTest(code=code, error=type(error).__name__), self.assertRaises(RuntimeUnavailable) as raised:
                self.run_execute(operation=fail, report=False, edit=False, call=lambda run: NativeMemoryStop._native(run))
            self.assertEqual(str(raised.exception), code)


class Audit(unittest.TestCase):
    def test_one_line_with_class_names_only(self):
        from cj_memory.typed_api import audit_failure
        error = tg.NotApplied(Unavailable('secret text'))
        with self.assertLogs('cj_usage.audit', 'WARNING') as logs:
            audit_failure('manage', error, *failure_fields(True, error)[:2], failure_fields(True, error)[3])
            audit_failure('withdraw', OperationWithheld('precommit', 'secret-action', True), 503, 'MEMORY_OUTCOME_UNKNOWN', 'unknown')
        self.assertEqual(logs.output, [
            'WARNING:cj_usage.audit:MEMORY_API_FAILURE kind=manage status=503 code=MEMORY_UNAVAILABLE outcome=failed '
            'error_class=NotApplied cause_class=Unavailable stage=-',
            'WARNING:cj_usage.audit:MEMORY_API_FAILURE kind=withdraw status=503 code=MEMORY_OUTCOME_UNKNOWN '
            'outcome=unknown error_class=OperationWithheld cause_class=- stage=precommit'])
        self.assertNotIn('secret', ''.join(logs.output))


if __name__ == '__main__':
    unittest.main()
