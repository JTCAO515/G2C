"""CJ_LIO_PLACE_CHECK metered lookup (`tool.lio_place_check.1`, RealTools.place_check): the shared AMap guard before the
ledger INTENT, the INTENT before the send, RECEIVED after a complete response, one attempt, an unknown outcome never retried,
quota and guard refusals that wrote nothing, the remaining time as the request timeout. Fake transport, no network."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from cj_agent.provider import DashScopeConfig, MeteredDashScopeProvider, M4_BASE, M4_MODEL
from cj_api import external_guard, lio_place_check as pc
from cj_api import real_services
from cj_api.local_app import ISSUER, scope_for
from cj_api.real_services import PLACE_CHECK_OUTPUT_LIMIT, PlaceCheckQuery, RealServices, RealTools
from cj_place.gaode import Response
from cj_place.https_transport import TransportResult
from cj_place.models import Search
from cj_usage.authorization_budget import LIMITS, AuthorizationBudget
from cj_usage.metered_exit import BudgetExceeded, BudgetUnknown, GuardedWireWrite

NOW = datetime(2026, 11, 4, tzinfo=timezone.utc)
KEY = 'synthetic-secret-not-real-123456'
SUBJECT = 'm4-synthetic-one'
SCOPE = scope_for(ISSUER, SUBJECT)
POIS = [dict(id='B000A8UIN8', name='故宫博物院', address='景山前街4号', location='116.397026,39.918058', typecode='110201'),
        dict(id='B000A8UIN9', name='故宫博物院-午门', address='景山前街4号', location='116.397,39.913')]


def body(pois=POIS, status='1', infocode='10000', info='OK'):
    return json.dumps(dict(status=status, info=info, infocode=infocode, count=str(len(pois)), pois=pois),
                      ensure_ascii=False).encode()


class Lookup(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.budget = AuthorizationBudget(Path(self.temp.name), clock=lambda: NOW)
        model = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, KEY), self.budget,
                                         transport=httpx.MockTransport(lambda request: httpx.Response(500)))
        subjects = frozenset({SUBJECT})
        self.tools = RealTools(RealServices(model, KEY, subjects, subjects, subjects))
        self.env = patch.dict(os.environ, {pc.SWITCH: '1', pc.SUBJECTS: json.dumps([SUBJECT]), 'CJ_EXTERNAL_GUARD': '0'})
        self.env.start()
        external_guard.reset_for_tests()
        self.events = []
        self.response = lambda request: TransportResult('received', 'ok', Response(
            request.binding_digest, request.origin, request.path, 200, body(), datetime.now(timezone.utc)))

    def tearDown(self):
        self.env.stop()
        external_guard.reset_for_tests()
        self.temp.cleanup()

    def states(self):
        return [row['state'] for row in self.budget.inspect()]

    def invoke(self, keyword='故宫博物院', timeout_ms=700, attempt='place-check-attempt-1'):
        prepared = self.tools.registrations['tool.lio_place_check.1'].prepare_input(
            PlaceCheckQuery(Search(keyword, '110000', 1, pc.CANDIDATES), 'lio-place-check-1', timeout_ms))
        operation = SimpleNamespace(binding=SimpleNamespace(scope=SCOPE), command=SimpleNamespace(attempt_id=attempt))
        real_acquire = external_guard.acquire

        def acquire(name, **kwargs):
            self.events.append(('guard', name, self.states()))
            return real_acquire(name, **kwargs)

        async def fetch(config, request, credentials, *, before_send=None, basic=False, send_under_fence=None, **kwargs):
            self.assertTrue(basic)
            self.assertIs(before_send(), True)
            self.events.append(('send', request.path, dict(request.params)['keywords'], config.timeout_seconds, self.states()))
            return self.response(request)

        output = []
        with patch.object(external_guard, 'acquire', acquire), patch.object(real_services, 'fetch_candidate', fetch):
            for chunk in prepared.bind_operation(operation, lambda: True)():
                if isinstance(chunk, GuardedWireWrite):
                    chunk.write()
                else:
                    output.append(chunk)
        return prepared, ''.join(output)

    def test_guard_then_intent_then_send_then_received_and_the_remaining_time_is_the_timeout(self):
        prepared, raw = self.invoke()
        self.assertEqual(self.events, [('guard', 'amap', []),
                                       ('send', '/v3/place/text', '故宫博物院', 0.7, ['INTENT'])])
        self.assertEqual(self.states(), ['RECEIVED'])
        (row,) = self.budget.inspect()
        self.assertEqual((row['kind'], row['receipt']['result_status'], row['receipt']['endpoint']),
                         ('place', 'ok', 'https://restapi.amap.com/v3/place/text'))
        self.assertEqual(json.loads(raw), [dict(id=p['id'], name=p['name'], location=p['location'], address=p['address'])
                                           for p in POIS])
        self.assertEqual(prepared.tool_output_limit, PLACE_CHECK_OUTPUT_LIMIT)
        original = prepared.original_bytes.decode()
        self.assertIn('110000', original)
        self.assertNotIn(KEY, original)
        # the module matches the first candidate by name
        results, counts = pc.check(['故宫博物院'], lambda name, timeout: json.loads(raw))
        self.assertEqual((results['故宫博物院']['amap_id'], counts['matched']), ('B000A8UIN8', 1))

    def test_a_guard_refusal_writes_no_intent_and_sends_nothing(self):
        with patch.dict(os.environ, {'CJ_EXTERNAL_GUARD': '1', 'CJ_GUARD_AMAP_BURST': '1', 'CJ_GUARD_AMAP_RATE': '0.1'}):
            external_guard.reset_for_tests()
            self.invoke(attempt='first')
            with self.assertRaises(pc.LookupSkipped) as refused:
                self.invoke(attempt='second')
        self.assertEqual(refused.exception.reason, 'guard')
        self.assertEqual(self.states(), ['RECEIVED'])                 # only the first call is in the ledger
        self.assertEqual([e[0] for e in self.events], ['guard', 'send', 'guard'])

    def test_an_exhausted_allowance_writes_no_intent_and_sends_nothing(self):
        with self.budget.connect() as db:
            db.executemany("INSERT INTO attempt VALUES(?,'place',?,'RECEIVED','{}')",
                           [('synthetic-place-' + str(i), '0' * 64) for i in range(LIMITS['place'][0])])
        before = len(self.budget.inspect())
        with self.assertRaises(pc.LookupSkipped) as refused:
            self.invoke()
        self.assertEqual(refused.exception.reason, 'quota')
        self.assertEqual(len(self.budget.inspect()), before)
        self.assertEqual([e[0] for e in self.events], ['guard'])

    def test_an_unknown_transport_outcome_stays_intent_and_reports_a_failure_to_the_breaker(self):
        self.response = lambda request: TransportResult('unknown', 'response_deadline_exceeded')
        reported = []
        with patch.object(external_guard, 'record', lambda name, ok: reported.append((name, ok))):
            with self.assertRaises(pc.PlaceOutcomeUnknown):             # the check counts it as `unknown`, not swallowed blindly
                self.invoke()
        self.assertEqual(self.states(), ['INTENT'])                   # never retried, never settled as received
        self.assertEqual(reported, [('amap', False)])

    def test_a_ledger_step_failure_is_a_plain_budget_unknown_never_a_place_outcome(self):
        # Opus re-review of #2244 P2-1: only the exchange with AMap and the reading of its answer may end in
        # PlaceOutcomeUnknown; the authorization ledger (begin, finish) is never swallowed as "AMap did not answer".
        for step, error, states in (('finish', OSError('disk'), ['INTENT']), ('finish', ValueError('bad'), ['INTENT']),
                                    ('finish', sqlite3.OperationalError('database is locked'), ['INTENT']),
                                    ('begin', OSError('disk'), []), ('begin', sqlite3.OperationalError('locked'), [])):
            with self.subTest(step=step, error=type(error).__name__):
                self.tearDown()
                self.setUp()
                with patch.object(self.budget, step, side_effect=error), self.assertRaises(BudgetUnknown) as raised:
                    self.invoke()
                self.assertNotIsInstance(raised.exception, pc.PlaceOutcomeUnknown)
                self.assertEqual(self.states(), states)
                sent = [e for e in self.events if e[0] == 'send']
                self.assertEqual(len(sent), 1 if step == 'finish' else 0)
                # and the check lets it through (it is worker._NEVER_SWALLOWED), never counting it as unknown

                def lookup(name, timeout):
                    raise raised.exception
                with self.assertRaises(BudgetUnknown):
                    pc.check(['a', 'b'], lookup)

    def test_a_transport_exception_or_an_unreadable_answer_is_a_place_outcome_unknown(self):
        def reset(request):
            raise OSError('connection reset')
        for label, response, parse in (('transport', reset, real_services.parse_response),
                                       ('unreadable', self.response, lambda *a, **k: (_ for _ in ()).throw(ValueError('x')))):
            with self.subTest(label):
                self.tearDown()
                self.setUp()
                self.response = response
                with patch.object(real_services, 'parse_response', parse), self.assertRaises(pc.PlaceOutcomeUnknown):
                    self.invoke()
                self.assertEqual(self.states(), ['INTENT'])
        # a received answer the parser classifies (here: an impossible receive time) is RECEIVED with no candidates
        self.tearDown()
        self.setUp()
        self.response = lambda request: TransportResult('received', 'ok', Response(
            request.binding_digest, request.origin, request.path, 200, body(), datetime(2020, 1, 1, tzinfo=timezone.utc)))
        _, raw = self.invoke()
        self.assertEqual((raw, self.states(), self.budget.inspect()[0]['receipt']['result_status']),
                         ('[]', ['RECEIVED'], 'invalid_response'))

    def test_a_provider_refusal_is_received_with_no_candidates(self):
        self.response = lambda request: TransportResult('received', 'ok', Response(
            request.binding_digest, request.origin, request.path, 200, body([], status='0', infocode='10001', info='INVALID'),
            datetime.now(timezone.utc)))
        _, raw = self.invoke()
        self.assertEqual(raw, '[]')
        self.assertEqual(self.states(), ['RECEIVED'])
        self.assertEqual(self.budget.inspect()[0]['receipt']['result_status'], 'provider_error')

    def test_an_account_off_the_list_or_a_bad_query_never_starts(self):
        with patch.dict(os.environ, {pc.SUBJECTS: '["m4-synthetic-other"]'}), self.assertRaises(BudgetUnknown):
            self.invoke()
        for timeout_ms in (0, 20001, 1.5):
            with self.subTest(timeout_ms=timeout_ms), self.assertRaises(BudgetUnknown):
                self.tools.registrations['tool.lio_place_check.1'].prepare_input(
                    PlaceCheckQuery(Search('故宫', '110000', 1, 3), 'lio-place-check-1', timeout_ms))
        with self.assertRaises(BudgetUnknown):
            self.tools.registrations['tool.lio_place_check.1'].prepare_input(('故宫', '110000'))
        self.assertEqual((self.events, self.budget.inspect()), ([], []))


class PlaceCheckHelper(unittest.TestCase):
    """RealTools.place_check over the worker's registered stream: one operation per distinct name, a new key each time,
    no further lookup after a refusal or an unknown outcome."""

    def setUp(self):
        self.env = patch.dict(os.environ, {pc.SWITCH: '1', pc.SUBJECTS: json.dumps([SUBJECT])})
        self.env.start()
        self.admitted = []

    def tearDown(self):
        self.env.stop()

    def run_check(self, names, outcomes, *, national=frozenset({SUBJECT}), admitted=True, tool_limit=2000):
        calls = []
        outcomes = iter(outcomes)

        class Worker:
            budget_exit = SimpleNamespace(output_limits=dict(model=2000, tool=tool_limit, memory=2000))

            def _registered_stream(self, binding, key, registration, argument):
                calls.append((key, registration, argument.search.keyword, argument.search.city, argument.timeout_ms))
                outcome = next(outcomes)
                if isinstance(outcome, BaseException):
                    raise outcome
                yield outcome

        def require_scope(scope):
            self.admitted.append(scope)
            if not admitted:
                raise BudgetUnknown('M4 synthetic subject not admitted')
        tools = RealTools.__new__(RealTools)
        tools.services = SimpleNamespace(national_subjects=national, require_scope=require_scope)
        results, counts = tools.place_check(Worker(), SimpleNamespace(scope=SCOPE), names, '110000')
        return calls, results, counts

    def test_each_name_is_its_own_registered_operation_with_the_time_left(self):
        found = json.dumps([dict(id='B000A8UIN8', name='故宫博物院', location='116.397026,39.918058', address=None)])
        calls, results, counts = self.run_check(['故宫博物院', '一家小店', '故宫博物院'], [found, '[]'])
        self.assertEqual([c[:4] for c in calls], [
            ('tool.lio_place_check.0.1', 'tool.lio_place_check.1', '故宫博物院', '110000'),
            ('tool.lio_place_check.0.2', 'tool.lio_place_check.1', '一家小店', '110000')])
        self.assertTrue(all(800 <= c[4] <= 1200 for c in calls))        # never less than MIN_REQUEST_SECONDS
        self.assertEqual((counts['matched'], counts['unverified']), (1, 1))
        self.assertIsNone(results['故宫博物院']['address'])

    def test_no_lookup_after_a_refusal_or_an_unknown_outcome(self):
        for outcome, reason in ((pc.LookupSkipped('quota'), 'quota'), (pc.LookupSkipped('guard'), 'guard'),
                                (BudgetExceeded('answer'), 'quota'), (pc.PlaceOutcomeUnknown('unknown'), 'unknown'),
                                (RuntimeError('cancelled'), 'error')):
            with self.subTest(outcome=type(outcome).__name__):
                calls, results, counts = self.run_check(['a', 'b', 'c'], [outcome])
                self.assertEqual(len(calls), 1)
                self.assertTrue(all(r['state'] == 'unverified' for r in results.values()))
                self.assertEqual(counts[reason], 3)

    def test_any_other_unknown_budget_outcome_is_not_swallowed(self):
        # the run ledger's claim/settle, the receipt write, the authority: raised for the worker's own handlers
        for message in ('original budget outcome unavailable', 'M4 original receipt unavailable'):
            with self.subTest(message=message), self.assertRaises(BudgetUnknown) as raised:
                self.run_check(['a', 'b'], [BudgetUnknown(message)])
            self.assertNotIsInstance(raised.exception, pc.PlaceOutcomeUnknown)

    def test_an_account_that_does_not_qualify_prepares_no_operation(self):
        for label, env, kwargs in (('off the list', {pc.SUBJECTS: '["m4-synthetic-other"]'}, {}),
                                   ('switch off', {pc.SWITCH: '0'}, {}),
                                   ('not national', {}, dict(national=frozenset())),
                                   ('not admitted', {}, dict(admitted=False)),
                                   ('run tool output limit 1999', {}, dict(tool_limit=1999))):
            with self.subTest(label), patch.dict(os.environ, env):
                calls, results, counts = self.run_check(['a', 'b'], [], **kwargs)
                self.assertEqual(calls, [])                                 # no operation, no reserve, no claim
                self.assertTrue(all(r['state'] == 'unverified' for r in results.values()))
                self.assertEqual(counts['error'], 2)

    def test_a_name_amap_cannot_take_is_skipped_without_a_request(self):
        calls, results, counts = self.run_check(['a|b', 'x' * 300, '故宫'], ['[]'])
        self.assertEqual([c[2] for c in calls], ['故宫'])
        self.assertEqual((counts['error'], counts['unverified']), (2, 1))


if __name__ == '__main__':
    unittest.main()
