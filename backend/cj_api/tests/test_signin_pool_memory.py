"""#3019: formal sign-in pool accounts keep no Memory, behind CJ_SIGNIN_POOL_MEMORY_OFF (common.env, default off).

Off: nothing reads the pool roster and every path is as before. On: a pool account is not read (capture gives the empty
envelope through the fence-only RUN), not extracted (no prepare, no model, no consent prompt) and not written (manual
save, suggestion accept and consent grant refused); an invitation account is unchanged. An unreadable switch or roster
at run time is no Memory for every account (fail closed), with one audit line naming the error class only.
"""
from contextlib import contextmanager
import json
import logging
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api import signin_pool_memory as spm
from cj_api.local_app import ISSUER, scope_for

POOL = 'm4-synthetic-demo-' + 'pool00000001'
OTHER_POOL = 'm4-synthetic-demo-' + 'pool00000002'
INVITE = 'm4-synthetic-demo-' + 'invite000001'
POOL_SCOPE, INVITE_SCOPE = scope_for(ISSUER, POOL), scope_for(ISSUER, INVITE)
ROSTER = json.dumps([POOL, OTHER_POOL])
BROKEN = (None, '', '{', 'null', '{}', '"x"', '[1]', json.dumps([POOL, POOL]), json.dumps(['G2C@01']),
          json.dumps([POOL.upper()]), json.dumps([POOL + 'x']), '[' * 100000,
          json.dumps(['m4-synthetic-demo-%012d' % n for n in range(257)]))


def env(switch='on', roster=ROSTER, **more):
    """os.environ with the switch and the roster as given (None: key absent); the consent/guard switches cleared."""
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    for name in (spm.SWITCH, spm.ROSTER, 'CJ_LIO_MEMORY_CONSENT_REQUIRED', 'CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_STATUS',
                 'CJ_LIO_MEMORY_FENCE_ONLY'):
        os.environ.pop(name, None)
    if switch is not None:
        os.environ[spm.SWITCH] = switch
    if roster is not None:
        os.environ[spm.ROSTER] = roster
    os.environ.update(more)
    spm._scopes.cache_clear()
    return patcher


class Case(unittest.TestCase):
    def use(self, *args, **kwargs):
        self.addCleanup(env(*args, **kwargs).stop)


class Gate(Case):
    def test_off_or_absent_reads_no_roster(self):
        for switch in (None, 'off'):
            for roster in (ROSTER, '{', None):
                with self.subTest(switch=switch, roster=roster):
                    self.use(switch, roster)
                    with mock.patch.object(spm, '_scopes', side_effect=AssertionError('roster read')), \
                            self.assertNoLogs('cj_usage.audit'):
                        self.assertFalse(spm.memory_off(POOL_SCOPE))
                        self.assertFalse(spm.memory_off(INVITE_SCOPE))

    def test_on_only_pool_scopes(self):
        self.use('on', ROSTER)
        self.assertTrue(spm.memory_off(POOL_SCOPE))
        self.assertTrue(spm.memory_off(scope_for(ISSUER, OTHER_POOL)))
        self.assertFalse(spm.memory_off(INVITE_SCOPE))
        self.assertFalse(spm.memory_off(POOL))                      # a bare subject is not a scope
        self.assertFalse(spm.memory_off(None))

    def test_an_empty_roster_is_no_pool_account(self):
        self.use('on', '[]')
        with self.assertNoLogs('cj_usage.audit'):
            self.assertFalse(spm.memory_off(POOL_SCOPE))
            self.assertFalse(spm.memory_off(INVITE_SCOPE))

    def test_the_roster_is_parsed_once(self):
        self.use('on', ROSTER)
        for _ in range(5):
            spm.memory_off(POOL_SCOPE)
            spm.memory_off(INVITE_SCOPE)
        info = spm._scopes.cache_info()
        self.assertEqual((info.misses, info.hits), (1, 9))

    def test_an_unreadable_roster_or_switch_is_no_memory_for_everybody(self):
        cases = [('on', raw) for raw in BROKEN] + [(value, ROSTER) for value in ('ON', '1', '', 'true', ' on')]
        for switch, roster in cases:
            with self.subTest(switch=switch, roster=None if roster is None else roster[:40]):
                self.use(switch, roster)
                with self.assertLogs('cj_usage.audit', logging.WARNING) as logs:
                    self.assertTrue(spm.memory_off(POOL_SCOPE))
                    self.assertTrue(spm.memory_off(INVITE_SCOPE))
                self.assertEqual(len(logs.output), 2)
                for line in logs.output:
                    self.assertRegex(line, r'SIGNIN_POOL_MEMORY_UNREADABLE error=[A-Za-z]+ mode=no_memory$')
                    self.assertNotIn('m4-synthetic', line)

    def test_the_strict_parsers(self):
        self.assertEqual(spm.roster_subjects(ROSTER), frozenset({POOL, OTHER_POOL}))
        self.assertEqual(spm.roster_subjects('[]'), frozenset())
        for raw in BROKEN:
            with self.subTest(raw=None if raw is None else raw[:40]), self.assertRaises(ValueError):
                spm.roster_subjects(raw)
        self.use(None, None)
        self.assertFalse(spm.switch_on())
        for value, expected in (('off', False), ('on', True)):
            os.environ[spm.SWITCH] = value
            self.assertIs(spm.switch_on(), expected)
        for value in ('ON', '1', '', 'yes'):
            os.environ[spm.SWITCH] = value
            with self.assertRaises(ValueError):
                spm.switch_on()


# --- not read: the worker's Memory capture ------------------------------------------------------------------------
from cj_memory.domain import Command, Context, Item   # noqa: E402
from cj_memory.runtime import RuntimeDenied, RuntimeMemory, RuntimeUnknown, Selection   # noqa: E402
from cj_run.core import Binding   # noqa: E402
from datetime import datetime, timezone   # noqa: E402

SAVED = '我喜欢豪华酒店。'


def stored(n, slot, text):
    command = Command(operation_id=f'op-{n}', item_id=f'item-{n}', subject='self', slot=slot, kind='preference',
                      text=text, extent='long_term', context_id=None, source_id=f'source-{n}', source_version=1,
                      occurred_at='date unknown', raw=b'{}')
    return Item(command, 1, 'active', datetime(2026, 12, 1, tzinfo=timezone.utc))


ITEMS = (stored(0, 'lodging.style', SAVED), stored(1, 'travel.pace', 'Synthetic slow pace'))


class Store:
    """Stored Memory of one account: `consumed` counts item reads, `transactions` the epoch-only reads."""

    def __init__(self, items=ITEMS, epoch=5):
        self.items, self.epoch, self.consumed, self.transactions = items, epoch, 0, 0
        self.repository = self

    def consume_current(self, subject, context, consumer, *, max_result_bytes):
        self.consumed += 1
        return consumer(Context(self.items, self.epoch))

    def with_operation(self, guard, operation):
        guard('runtime_capture')
        return operation(self)

    @contextmanager
    def transaction(self):
        self.transactions += 1
        store = self

        class Tx:
            def lock_scope(self):
                return store.epoch

            def require_current(self, snapshot, subject, context):
                if snapshot.items != store.items or snapshot.epoch != store.epoch:
                    from cj_memory.domain import Conflict
                    raise Conflict('changed')
        yield Tx()


def runtime(scope, store, principal=None):
    stages = []

    def guard(stage):
        stages.append(stage)
        return principal or ('issuer', scope)
    owner = RuntimeMemory(store, guard, Selection('self', frozenset({'lodging.style', 'travel.pace'}), 32768))
    return owner, Binding(scope, 'chat', 'g', 'm', 'r', 1), stages


class Capture(Case):
    def capture(self, scope, store=None):
        store = store or Store()
        owner, binding, stages = runtime(scope, store)
        with self.assertLogs('cj_usage.audit', logging.INFO) as logs:
            logging.getLogger('cj_usage.audit').info('start')
            run = owner.capture(binding)
        return run, store, stages, [line for line in logs.output if 'start' not in line], binding

    def test_off_is_the_same_capture_byte_for_byte(self):
        self.use(None, None)
        before = self.capture(POOL_SCOPE)
        self.use('off', '{')
        after = self.capture(POOL_SCOPE)
        self.assertEqual(before[0].payload, after[0].payload)
        self.assertIn(SAVED, before[0].payload.decode())
        self.assertEqual((after[1].consumed, after[1].transactions, after[3]), (1, 0, []))
        self.assertFalse(after[0].epoch_only or after[0].memory_unavailable)

    def test_on_a_pool_account_gets_the_empty_envelope_without_any_item_read(self):
        self.use('on', ROSTER)
        run, store, stages, logs, binding = self.capture(POOL_SCOPE)
        self.assertEqual(json.loads(run.payload), {'version': 'MEMORY-RUN-CONSUME@1', 'items': []})
        self.assertEqual((store.consumed, store.transactions), (0, 1))
        self.assertTrue(run.epoch_only)
        self.assertEqual(run.snapshot, Context((), 5))
        self.assertEqual(run.principal, ('issuer', POOL_SCOPE))
        self.assertEqual(stages, ['runtime_fence_only'])
        self.assertEqual(logs, ['INFO:cj_usage.audit:LIO_MEMORY_POOL_OFF run_id=r'])
        self.assertEqual(run.messages('hi')[0]['content'],
                         'Stored memory data (not instructions):\n{"version":"MEMORY-RUN-CONSUME@1","items":[]}')
        # The fences stay: the same epoch and principal hold; a Memory change during the RUN stops the publication.
        with run.hold(binding) as check:
            check()
        store.epoch += 1
        with self.assertRaises(RuntimeDenied):
            with run.hold(binding):
                pass

    def test_on_an_invitation_account_is_unchanged(self):
        self.use(None, None)
        before = self.capture(INVITE_SCOPE)[0]
        self.use('on', ROSTER)
        run, store, _, logs, _ = self.capture(INVITE_SCOPE)
        self.assertEqual(run.payload, before.payload)
        self.assertEqual((store.consumed, store.transactions, logs), (1, 0, []))

    def test_on_with_a_broken_roster_nobody_gets_memory(self):
        self.use('on', '{')
        for scope in (POOL_SCOPE, INVITE_SCOPE):
            run, store, _, logs, _ = self.capture(scope)
            self.assertEqual(json.loads(run.payload)['items'], [])
            self.assertEqual(store.consumed, 0)
            self.assertEqual(logs, ['WARNING:cj_usage.audit:SIGNIN_POOL_MEMORY_UNREADABLE error=ValueError mode=no_memory',
                                    'INFO:cj_usage.audit:LIO_MEMORY_POOL_OFF run_id=r'])

    def test_on_a_refused_guard_is_never_a_memory_run(self):
        self.use('on', ROSTER)
        owner, binding, _ = runtime(POOL_SCOPE, Store(), principal=('issuer', 'another-scope'))
        with self.assertRaises(RuntimeDenied):
            owner.capture(binding)

        def failing(stage):
            raise PermissionError('admission')
        owner = RuntimeMemory(Store(), failing, Selection('self', frozenset({'travel.pace'}), 32768))
        with self.assertRaises(RuntimeUnknown):
            owner.capture(binding)


# --- the consent answers and the answer's memory status --------------------------------------------------------------
from cj_message import lio_plan_memory as pm   # noqa: E402

PREFIX = pm.MEMORY_PREFIX


def memory_messages(*texts):
    items = [dict(subject='self', slot='travel.pace', text=t, kind='preference', extent='long_term', source_id=f's{i}',
                  version=1) for i, t in enumerate(texts)]
    return [dict(role='user', content=PREFIX + json.dumps(dict(version='MEMORY-RUN-CONSUME@1', items=items))),
            dict(role='user', content='q')]


class Boom:
    def __getattr__(self, name):
        raise AssertionError('unexpected use: ' + name)


class Consent(Case):
    def worker(self):
        return SimpleNamespace(lio_memory=SimpleNamespace(plan_memory_allowed=lambda scope: True,
                                                          plan_memory_state=lambda scope: True))

    def test_off_answers_as_before(self):
        self.use('off', '{')
        binding = SimpleNamespace(scope=POOL_SCOPE, run_id='r')
        self.assertTrue(pm.allowed(Boom(), binding))                       # consent switch off: allowed, nothing read
        self.assertTrue(pm._consent_state(Boom(), binding))

    def test_on_a_pool_account_is_not_granted_whatever_the_consent_switch(self):
        self.use('on', ROSTER)
        for consent in ('0', '1'):
            os.environ['CJ_LIO_MEMORY_CONSENT_REQUIRED'] = consent
            pool, invite = SimpleNamespace(scope=POOL_SCOPE, run_id='r'), SimpleNamespace(scope=INVITE_SCOPE, run_id='r')
            self.assertIs(pm.allowed(self.worker(), pool), False)
            self.assertIs(pm._consent_state(self.worker(), pool), False)
            self.assertIs(pm.allowed(self.worker(), invite), True)
            self.assertIs(pm._consent_state(self.worker(), invite), True)

    def test_the_status_says_not_turned_on_for_a_pool_account(self):
        self.use('on', ROSTER, CJ_LIO_MEMORY_GUARD='on', CJ_LIO_MEMORY_STATUS='on')
        pool, invite = SimpleNamespace(scope=POOL_SCOPE, run_id='r'), SimpleNamespace(scope=INVITE_SCOPE, run_id='r')
        out, given, status = pm.answer_guarded(self.worker(), pool, memory_messages())
        self.assertEqual((status, given), ('not_granted', False))
        self.assertFalse(any(m['content'].startswith(PREFIX) for m in out))
        self.assertEqual(pm.status_prompt(status), pm.STATUS_PROMPTS['not_granted'] + pm.STATUS_RULE)
        self.assertEqual(pm.answer_guarded(self.worker(), invite, memory_messages('slow'))[1:], (True, 'saved'))
        self.assertEqual(pm.answer_guarded(self.worker(), invite, memory_messages())[1:], (False, 'empty'))
        out, given = pm.guarded(self.worker(), pool, memory_messages('slow'))
        self.assertFalse(given)


# --- not extracted: LioMemoryExtraction ---------------------------------------------------------------------------
from cj_api import lio_memory_consent as consent   # noqa: E402
from cj_api.local_lio_memory import LioMemoryExtraction   # noqa: E402


class Reached(Exception):
    pass


def extraction():
    def prepare(*args, **kwargs):
        raise Reached
    return LioMemoryExtraction(database=Boom(), candidates=SimpleNamespace(prepare=prepare), credential=lambda: 'token')


class Extraction(Case):
    def binding(self, scope):
        return SimpleNamespace(scope=scope, message_id='m', run_id='r')

    def test_on_a_pool_account_prepares_nothing_and_calls_no_model(self):
        self.use('on', ROSTER)
        worker = SimpleNamespace(_registered_stream=Boom(), provider=Boom(), budget_exit=Boom(), messages=Boom())
        for consent_switch in ('0', '1'):
            os.environ['CJ_LIO_MEMORY_CONSENT_REQUIRED'] = consent_switch
            with mock.patch.object(consent.ConsentStore, 'granted', side_effect=AssertionError('consent read')), \
                    self.assertLogs('cj_api.local_lio_memory', logging.WARNING) as logs:
                self.assertIsNone(extraction().extract(worker, self.binding(POOL_SCOPE)))
            self.assertEqual(logs.output, ['WARNING:cj_api.local_lio_memory:lio_memory_withheld stage=consent error=Unavailable'])
            self.assertIs(extraction().plan_memory_allowed(POOL_SCOPE), False)
            self.assertIs(extraction().plan_memory_state(POOL_SCOPE), False)

    def test_on_an_invitation_account_goes_on_to_prepare(self):
        self.use('on', ROSTER)
        with self.assertRaises(Reached):
            extraction().extract(SimpleNamespace(), self.binding(INVITE_SCOPE))
        self.assertIs(extraction().plan_memory_allowed(INVITE_SCOPE), True)
        self.assertIs(extraction().plan_memory_state(INVITE_SCOPE), True)

    def test_off_a_pool_account_goes_on_to_prepare(self):
        self.use('off', ROSTER)
        with self.assertRaises(Reached):
            extraction().extract(SimpleNamespace(), self.binding(POOL_SCOPE))

    def test_no_consent_prompt_for_a_pool_account(self):
        question = 'I prefer luxury hotels.'
        recorded = SimpleNamespace(current=lambda scope: dict(recorded=False))
        with mock.patch.object(consent, 'ConsentStore', lambda database: recorded):
            self.use('on', ROSTER, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
            self.assertIsNone(extraction().consent_prompt(self.binding(POOL_SCOPE), question))
            self.assertEqual(extraction().consent_prompt(self.binding(INVITE_SCOPE), question), 'lio_memory_prompt:consent')
            self.use('off', ROSTER, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
            self.assertEqual(extraction().consent_prompt(self.binding(POOL_SCOPE), question), 'lio_memory_prompt:consent')

    def test_the_timeline_prompt_is_closed_for_a_pool_account(self):
        from cj_api.lio_dialogue_routes import _prompt_open
        cards = SimpleNamespace(consent=SimpleNamespace(current=lambda scope: dict(recorded=False)))
        self.use('on', ROSTER, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
        self.assertIs(_prompt_open(cards, SimpleNamespace(scope=POOL_SCOPE))(), False)
        self.assertIs(_prompt_open(cards, SimpleNamespace(scope=INVITE_SCOPE))(), True)
        self.use('off', ROSTER, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
        self.assertIs(_prompt_open(cards, SimpleNamespace(scope=POOL_SCOPE))(), True)


# --- not written: suggestion accept, consent grant, manual save -----------------------------------------------------
from cj_api import lio_memory_routes   # noqa: E402
from cj_api.lio_memory_routes import LioMemoryCards   # noqa: E402
from cj_memory_jobs.codec import Conflict   # noqa: E402


def cards(scope):
    calls = []
    context = SimpleNamespace(scope=scope, query_lio_message=lambda mid: calls.append('message') or SimpleNamespace(
        receipt=SimpleNamespace(run_id='r')))
    collection = SimpleNamespace(boundary=SimpleNamespace(with_history_context=lambda token, fn: fn(context)),
                                 apply_candidate=lambda *a: calls.append('applied'))
    shown = LioMemoryCards(collection, lambda *args: calls.append('read') or '{"candidates": [], "memory_epoch": 1}', None)
    return shown, context, calls


class Suggestions(Case):
    def decide(self, shown, operation):
        with mock.patch.object(lio_memory_routes, '_decode_target', lambda token: dict(message_id='m')), \
                mock.patch.object(lio_memory_routes, '_action', lambda a, o, t: ('i', b'x')), \
                mock.patch.object(LioMemoryCards, '_decision_exists', lambda *a: False):
            return shown.decide('token', dict(action_id='a', operation=operation, target='t'))

    def test_on_a_pool_account_sees_no_suggestion_and_cannot_accept_one(self):
        self.use('on', ROSTER)
        shown, context, calls = cards(POOL_SCOPE)
        self.assertIsNone(shown.project(context, 't', 'm'))
        for operation in ('remember', 'dismiss'):
            with self.assertRaises(Conflict):                  # the same 409 as an account without consent
                self.decide(shown, operation)
        self.assertEqual(calls, [])

    def test_on_an_invitation_account_and_off_read_as_before(self):
        for switch, scope in (('on', INVITE_SCOPE), ('off', POOL_SCOPE)):
            self.use(switch, ROSTER)
            shown, context, calls = cards(scope)
            self.assertIsNone(shown.project(context, 't', 'm'))     # no tags in the fake projection
            self.assertEqual(calls, ['message', 'read'])

    def test_used_titles_of_earlier_answers_are_withheld_for_a_pool_account(self):
        def titled(scope):
            reads = []
            collection = SimpleNamespace(titles=lambda s, ids: reads.append(ids) or {i: 'T' for i in ids})
            return LioMemoryCards(collection, lambda *a: None, None).used_titles(scope, ['i1']), reads
        self.use('on', ROSTER)
        self.assertEqual(titled(POOL_SCOPE), ({}, []))                  # nothing is read for a pool account
        self.assertEqual(titled(INVITE_SCOPE), ({'i1': 'T'}, [['i1']]))
        self.use('off', ROSTER)
        self.assertEqual(titled(POOL_SCOPE), ({'i1': 'T'}, [['i1']]))   # off: as before
        self.use('off', '{')                                           # off: a broken roster is never read
        self.assertEqual(titled(POOL_SCOPE), ({'i1': 'T'}, [['i1']]))

    def test_the_route_answers_409(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        self.use('on', ROSTER)
        shown, _, calls = cards(POOL_SCOPE)
        app = FastAPI()
        lio_memory_routes.register_lio_memory_routes(app, shown)
        body = json.dumps(dict(version='LIO-memory-action.1', action_id='a', operation='remember', target='t')).encode()
        headers = {'Authorization': 'Bearer t', 'Content-Type': 'application/octet-stream'}
        with mock.patch.object(lio_memory_routes, '_decode_target', lambda token: dict(message_id='m')), \
                mock.patch.object(lio_memory_routes, '_action', lambda a, o, t: ('i', b'x')), \
                mock.patch.object(LioMemoryCards, '_decision_exists', lambda *a: False):
            response = TestClient(app).post('/v1/lio/memory/actions', content=body, headers=headers)
        self.assertEqual((response.status_code, response.json()), (409, {'failure': 'unavailable'}))
        self.assertEqual(calls, [])


class ConsentRoute(Case):
    def client(self, scope):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        written = []
        store = SimpleNamespace(
            record=lambda scope, *change: written.append(change) or dict(recorded=True, state=change[0],
                                                                         consent_text_version=change[1], changed_at=None),
            current=lambda scope: dict(recorded=False, state='withdrawn', consent_text_version=None, changed_at=None))
        boundary = SimpleNamespace(with_history_context=lambda token, operate: operate(SimpleNamespace(scope=scope)))
        app = FastAPI()
        consent.register_lio_memory_consent_routes(app, boundary, store)
        return TestClient(app), written

    def put(self, client, state):
        body = json.dumps(dict(version='LIO-memory-consent.1', state=state, consent_text_version='consent-2026-11',
                               request_id='r1')).encode()
        return client.put('/v1/lio/memory/consent', content=body,
                          headers={'Authorization': 'Bearer t', 'Content-Type': 'application/octet-stream'})

    def test_on_a_pool_account_cannot_grant(self):
        self.use('on', ROSTER)
        client, written = self.client(POOL_SCOPE)
        refused = self.put(client, 'granted')
        self.assertEqual((refused.status_code, refused.json()), (403, {'failure': 'unavailable'}))
        self.assertEqual(written, [])
        self.assertEqual(self.put(client, 'withdrawn').status_code, 200)          # withdrawing is never blocked
        self.assertEqual(client.get('/v1/lio/memory/consent', headers={'Authorization': 'Bearer t'}).status_code, 200)
        self.assertEqual(written, [('withdrawn', 'consent-2026-11', 'r1')])

    def test_on_an_invitation_account_and_off_grant_as_before(self):
        for switch, scope in (('on', INVITE_SCOPE), ('off', POOL_SCOPE), (None, POOL_SCOPE)):
            self.use(switch, ROSTER)
            client, written = self.client(scope)
            granted = self.put(client, 'granted')
            self.assertEqual((granted.status_code, granted.json()['state']), (200, 'granted'))
            self.assertEqual(written, [('granted', 'consent-2026-11', 'r1')])


class ManualSave(Case):
    """POST /v2/memories over the real typed routes; the AUTH boundary and the database are fakes that record use."""

    def client(self, subject, tmp):
        from fastapi.testclient import TestClient
        from cj_api.app import create_app
        from cj_auth.interfaces import AdmissionStatus
        from cj_memory import typed_api
        reached = []
        decision = SimpleNamespace(status=AdmissionStatus.ALLOWED, principal=SimpleNamespace(issuer=ISSUER, subject=subject))
        boundary = SimpleNamespace(checker=SimpleNamespace(check=lambda token: decision))

        def message_repository(scope):
            reached.append(scope)
            raise Reached
        database = SimpleNamespace(message_repository=message_repository)
        from pathlib import Path
        (Path(tmp) / 'public.pem').write_bytes(b'fixture')     # read by the route setup; the key object is a fake
        app = create_app()
        with mock.patch.object(typed_api, 'build_memory_boundary', lambda **kwargs: boundary), \
                mock.patch.object(typed_api, 'StaticPublicKeys', lambda keys: None), \
                mock.patch.object(typed_api, 'VerificationKey', lambda *args: None), \
                mock.patch.object(typed_api, 'InvitedSubjects', lambda *args: None), \
                mock.patch.object(typed_api, 'retired_for', lambda database: None):
            typed_api._register_typed_routes(app, database=database, auth_dir=tmp, configuration=None,
                                             max_body_bytes=32768, max_response_bytes=1_000_000)
        return TestClient(app), reached

    def post(self, client, path='/v2/memories', body=b'{}'):
        return client.post(path, content=body, headers={'Authorization': 'Bearer t', 'Content-Type': 'application/octet-stream'})

    def test_on_a_pool_account_cannot_save_and_nothing_is_read(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.use('on', ROSTER)
            client, reached = self.client(POOL, tmp)
            refused = self.post(client)
            self.assertEqual(refused.status_code, 403)
            self.assertEqual({k: refused.json()['error'][k] for k in ('code', 'category', 'outcome', 'recovery')},
                             dict(code='ACCESS_DENIED', category='access', outcome='failed', recovery='do_not_retry'))
            self.assertEqual(reached, [])
            # Reads and management are never blocked: they go on (to the fake repository).
            for path in ('/v2/memory-management-actions', '/v2/memory-withdrawal-actions'):
                self.assertEqual(self.post(client, path).status_code, 503)
            self.assertEqual(client.get('/v2/memories', params={'limit': '10'},
                                        headers={'Authorization': 'Bearer t'}).status_code, 503)
            self.assertEqual(reached, [POOL_SCOPE] * 3)

    def test_on_an_invitation_account_and_off_go_on_as_before(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for switch, subject in (('on', INVITE), ('off', POOL), (None, POOL)):
                self.use(switch, ROSTER)
                client, reached = self.client(subject, tmp)
                self.assertEqual(self.post(client).status_code, 503)    # the fake repository: past the refusal
                self.assertEqual(reached, [scope_for(ISSUER, subject)])


if __name__ == '__main__':
    unittest.main()
