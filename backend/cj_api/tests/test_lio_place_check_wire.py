"""CJ_LIO_PLACE_CHECK wiring: v2 plan_and_save and v3 calendar.plan commit one `lio_place_check.1` effect after the trip
commit and before `completed`; switched off nothing changes; any failure leaves the save and `completed` as they were;
the timeline ignores the effect. (The metered lookup is in test_lio_place_check_lookup.py, the route's data path in
lio_place_check_pg.py.)"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cj_agent.draft import proposal_id_for
from cj_api import lio_place_check as pc
from cj_api.lio_dialogue_routes import _json, _message
from cj_api.local_app import ISSUER, scope_for
from cj_api.local_lio_calendar import LioCalendar
from cj_api.local_lio_planning import LioPlanSave, PlanningDetails
from cj_message.lio_timeline import TimelineMessage
from cj_run.core import Binding
from cj_trip.domain import Proposal, ProposalDetail, Receipt, packed

SUBJECT = 'place-check-account'
SCOPE = scope_for(ISSUER, SUBJECT)
ON = {pc.SWITCH: '1', pc.SUBJECTS: json.dumps([SUBJECT])}
BINDING = Binding(SCOPE, 'lio-dialogue-' + '1' * 32, 'g1', 'plan-message', 'run-1', 3)
PALACE = dict(id='B000A8UIN8', name='故宫博物院', location='116.397026,39.918058', address='景山前街4号')
CITY = SimpleNamespace(adcode='110000', name='北京市')


BASE = json.loads((Path(__file__).resolve().parents[3] / 'contracts/trip/structured-examples.3.json').read_bytes())['base']


def item(item_id, text, day, *, kind='unknown', fixed=None):
    # The calendar publisher's shape for a model row (calendar_plan.compose): the row's place_name is the item text.
    value = deepcopy(BASE['items'][0])
    for edge in ('start', 'end'):
        value['schedule'][edge]['day_index'] = day
    return dict(value, id=item_id, text=text, source_category=kind, fixed=fixed or {'state': 'known', 'value': False})


SAVED = [item('kept-1', '天坛', 1), item('flight', '我的航班 CA123', 1, kind='user_provided', fixed={'state': 'known', 'value': True}),
         item('d1-a', '故宫博物院', 1), item('d1-b', '一家小店', 2), item('d2-a', '故宫博物院', 3)]
CONTENT = packed(dict(BASE, title='北京', items=SAVED))


class Repository:
    """Read-only: the two reads after_save makes. Any other attribute (a write) fails the test."""

    def __init__(self, content=CONTENT, *, version=2, receipt=True):
        self.content, self.version, self.receipt, self.calls = content, version, receipt, []

    def query_action(self, action_id):
        self.calls.append(('query_action', action_id))
        if not self.receipt:
            return None
        return Receipt(action_id, 'accept', proposal_id_for('run-1'), 'h' * 64, 'trip-run-0', self.version)

    def proposal_detail(self, proposal_id):
        self.calls.append(('proposal_detail', proposal_id))
        return ProposalDetail(Proposal(proposal_id, 'trip-run-0', self.version - 1, 'lio-calendar-plan.1', 1764700000, self.content),
                              'h' * 64, 'accepted')


def publisher(repository=None, *, kept=('kept-1',)):
    previous = SimpleNamespace(trip=SimpleNamespace(content=json.dumps(dict(items=[dict(id=i) for i in kept])).encode()))
    return SimpleNamespace(repository=repository or Repository(), source=SimpleNamespace(contexts={BINDING: previous}),
                           generation_used=None)


class Tools:
    def __init__(self, lookup=None):
        self.calls = []
        self.lookup = lookup or (lambda name, timeout: [PALACE] if name == '故宫博物院' else [])

    def place_check(self, worker, binding, names, adcode):
        self.calls.append((binding, tuple(names), adcode))
        return pc.check(names, self.lookup)


class Worker:
    def __init__(self, tools=None, *, fail_effect=False):
        self.events, self.tools, self.fail_effect = [], tools if tools is not None else Tools(), fail_effect
        self.lio_city_context = CITY
        self.message_context = None
        self.drafts = object()
        self.messages = SimpleNamespace(query=lambda _: SimpleNamespace(raw=b'{"text":"plan three days in Beijing"}'))

    def _draft(self, binding, state, *args):
        return state, proposal_id_for(binding.run_id)

    def _event(self, binding, state, kind, value='', **kwargs):
        if self.fail_effect and kind == 'effect_committed':
            raise RuntimeError('effect write failed')
        self.events.append((kind, value))
        return SimpleNamespace(sequence=state.sequence + 1)


@contextmanager
def switch(values):
    with patch.dict(os.environ, values):
        for name in (pc.SWITCH, pc.SUBJECTS):
            if name not in values:
                os.environ.pop(name, None)
        yield


def run_calendar(worker, pub):
    class Calendar(LioCalendar):
        def __init__(self):
            self.database = None

        def current(self, *args):
            return None

        def _publisher(self, *args, **kwargs):
            return pub
    Calendar().plan(worker, BINDING, SimpleNamespace(sequence=5), PlanningDetails('北京', {'fixed_items': []}, None, ()),
                    'zh', day_count=2, start_date=None)
    return worker.events


def run_plan_and_save(worker, pub):
    class Database:
        @contextmanager
        def connect(self, scope):
            @contextmanager
            def cursor():
                yield None
            yield SimpleNamespace(cursor=cursor)

    class Save(LioPlanSave):
        def __init__(self):
            self.database, self.confirmation = Database(), None
            self.context_publisher = SimpleNamespace(repository=SimpleNamespace(lio_current_trip=lambda *a: None))
            self.source_window = self.grouped = False
    with patch('cj_api.local_lio_planning.original_needs', lambda cursor, binding: ('needs-1', 1, 'a' * 64)), \
            patch('cj_api.local_lio_planning.LioPlanPublisher', lambda *a, **k: pub):
        Save()(worker, BINDING, SimpleNamespace(sequence=5), PlanningDetails('北京', {'fixed_items': []}, None, ()), 'zh')
    return worker.events


PATHS = (('v3 calendar.plan', run_calendar), ('v2 plan_and_save', run_plan_and_save))


class Wiring(unittest.TestCase):
    def test_switched_off_nothing_is_read_looked_up_or_written_and_the_events_are_unchanged(self):
        for label, run in PATHS:
            for values in ({}, {pc.SWITCH: '0', pc.SUBJECTS: json.dumps([SUBJECT])}, {pc.SWITCH: '1'},
                           {pc.SWITCH: '1', pc.SUBJECTS: '["another-account"]'}):
                with self.subTest(path=label, env=values), switch(values):
                    tools, repository = Tools(), Repository()
                    events = run(Worker(tools), publisher(repository))
                    self.assertEqual([kind for kind, _ in events], ['text_delta', 'completed'])
                    self.assertEqual((tools.calls, repository.calls), ([], []))

    def test_switched_on_one_effect_between_the_answer_and_completed_and_nothing_else_differs(self):
        for label, run in PATHS:
            with self.subTest(path=label):
                with switch({}):
                    off = run(Worker(), publisher())
                tools, repository = Tools(), Repository()
                before = deepcopy(repository.content)
                with switch(ON):
                    on = run(Worker(tools), publisher(repository))
                self.assertEqual([e for e in on if not e[1].startswith(pc.EFFECT)], off)
                self.assertEqual([kind for kind, _ in on], ['text_delta', 'effect_committed', 'completed'])
                self.assertEqual(on[0], off[0])                              # the same answer text, written first
                # only this run's new model places, each distinct name once; kept and fixed items never leave the server
                self.assertEqual(tools.calls, [(BINDING, ('故宫博物院', '一家小店', '故宫博物院'), '110000')])
                payload = pc.read_effect(on[1][1])
                self.assertEqual((payload['version'], payload['trip_id'], payload['trip_version']),
                                 ('LIO-place-check.1', 'trip-run-0', 2))
                self.assertEqual([row['item_id'] for row in payload['checks']], ['d1-a', 'd1-b', 'd2-a'])
                self.assertEqual(payload['checks'][0]['place_check']['amap_id'], 'B000A8UIN8')
                self.assertEqual(payload['checks'][2]['place_check'], payload['checks'][0]['place_check'])
                self.assertEqual(set(payload['checks'][1]['place_check']), {'state', 'provider', 'checked_at'})
                self.assertNotIn('天坛', on[1][1])
                self.assertNotIn('CA123', on[1][1])
                # the trip is only read back: the exact saved bytes, no write
                self.assertEqual(repository.content, before)
                self.assertEqual([c[0] for c in repository.calls], ['query_action', 'proposal_detail'])
                self.assertEqual(repository.calls[0][1], 'lio-plan-run-1')

    def test_every_lookup_failure_still_saves_and_completes_with_unverified_rows(self):
        def raises(error):
            def lookup(name, timeout):
                raise error
            return lookup
        for reason, lookup in (('quota', raises(pc.LookupSkipped('quota'))), ('guard', raises(pc.LookupSkipped('guard'))),
                               ('provider error', raises(RuntimeError('provider'))), ('timeout', raises(TimeoutError())),
                               ('no result', lambda name, timeout: [])):
            for label, run in PATHS:
                with self.subTest(reason=reason, path=label), switch(ON):
                    events = run(Worker(Tools(lookup)), publisher())
                    self.assertEqual([kind for kind, _ in events], ['text_delta', 'effect_committed', 'completed'])
                    checks = pc.read_effect(events[1][1])['checks']
                    self.assertEqual(len(checks), 3)
                    self.assertTrue(all(row['place_check']['state'] == 'unverified' for row in checks))

    def test_an_unknown_place_outcome_still_saves_and_completes(self):
        def unknown(name, timeout):
            raise pc.PlaceOutcomeUnknown('original place check outcome unknown')
        for label, run in PATHS:
            with self.subTest(path=label), switch(ON), self.assertLogs('cj_usage.audit', level='INFO') as logs:
                events = run(Worker(Tools(unknown)), publisher())
                self.assertEqual([kind for kind, _ in events], ['text_delta', 'effect_committed', 'completed'])
                self.assertTrue(all(r['place_check']['state'] == 'unverified' for r in pc.read_effect(events[1][1])['checks']))
                self.assertIn('error=0 unknown=2', '\n'.join(logs.output))   # two distinct names: the call and the one after

    def test_what_the_worker_never_swallows_is_raised_after_the_commit(self):
        from cj_agent.worker import _Stopped
        from cj_usage.metered_exit import BudgetUnknown

        def ledger_unknown(name, timeout):
            raise BudgetUnknown('original budget outcome unavailable')

        class StoppedWorker(Worker):
            def _event(self, binding, state, kind, value='', **kwargs):
                if kind == 'effect_committed':
                    raise _Stopped(None)
                return super()._event(binding, state, kind, value, **kwargs)
        for label, make, error in (('ledger unknown in a lookup', lambda: Worker(Tools(ledger_unknown)), BudgetUnknown),
                                   ('run stopped at the effect', lambda: StoppedWorker(), _Stopped)):
            for path, run in PATHS:
                with self.subTest(case=label, path=path), switch(ON), self.assertRaises(error):
                    worker = make()
                    run(worker, publisher())
                self.assertEqual([kind for kind, _ in worker.events], ['text_delta'])   # no effect, no `completed` here

    def test_the_time_budget_leaves_the_rest_unverified(self):
        clock = [0.0]

        def slow(name, timeout):
            clock[0] += 1.1
            return [PALACE]

        class Timed(Tools):
            def place_check(self, worker, binding, names, adcode):
                return pc.check(names, slow, clock=lambda: clock[0])
        with switch(ON):
            events = run_calendar(Worker(Timed()), publisher())
        checks = pc.read_effect(events[1][1])['checks']
        self.assertEqual([row['place_check']['state'] for row in checks], ['matched', 'unverified', 'matched'])

    def test_anything_else_that_fails_commits_nothing_and_completes_as_switched_off(self):
        with switch({}):
            off = {path: run(Worker(), publisher()) for path, run in PATHS}
        cases = (
            ('tools raise', lambda: (Worker(SimpleNamespace(place_check=lambda *a: 1 / 0)), publisher())),
            ('no lookup on the tools', lambda: (Worker(SimpleNamespace()), publisher())),
            ('no city', lambda: (setattr(w := Worker(), 'lio_city_context', None) or w, publisher())),
            ('no receipt for this run', lambda: (Worker(), publisher(Repository(receipt=False)))),
            ('unreadable content', lambda: (Worker(), publisher(Repository(content=b'not json')))),
            ('no new items', lambda: (Worker(), publisher(kept=('kept-1', 'd1-a', 'd1-b', 'd2-a')))),
            ('effect write fails', lambda: (Worker(fail_effect=True), publisher())),
            ('odd results', lambda: (Worker(SimpleNamespace(place_check=lambda *a: ({'故宫博物院': 'x'}, {}))), publisher())),
        )
        for label, make in cases:
            for path, run in PATHS:
                with self.subTest(case=label, path=path), switch(ON), self.assertLogs('cj_usage.audit', level='INFO') as logs:
                    worker, pub = make()
                    self.assertEqual(run(worker, pub), off[path])
                line = '\n'.join(logs.output)
                self.assertIn('LIO_PLACE_CHECK_SKIPPED run_id=run-1', line)
                self.assertNotIn('故宫', line)

    def test_generic_labels_are_neither_looked_up_nor_listed_and_are_counted(self):
        # The rich PG fixture's meal rows ('Lunch（午餐）', '午餐') and other labels that are not places.
        rows = [item('d1-a', '故宫博物院', 1), item('lunch-1', 'Lunch（午餐）', 1), item('dinner-1', '晚餐', 1),
                item('d1-free', '自由活动', 2), item('lunch-2', '午餐：', 2), item('d2-in', 'Check-in', 2),
                item('lunch-3', '午餐：鼎泰丰', 3)]
        content = packed(dict(BASE, title='北京', items=rows))
        for label, run in PATHS:
            with self.subTest(path=label), switch(ON), self.assertLogs('cj_usage.audit', level='INFO') as logs:
                tools = Tools()
                events = run(Worker(tools), publisher(Repository(content)))
                checks = pc.read_effect(events[1][1])['checks']
                self.assertEqual(tools.calls[0][1], ('故宫博物院', '午餐：鼎泰丰'))
                self.assertEqual([row['item_id'] for row in checks], ['d1-a', 'lunch-3'])
                self.assertIn('skipped_generic=5', '\n'.join(logs.output))
        only = packed(dict(BASE, title='北京', items=rows[1:6]))
        for label, run in PATHS:
            with self.subTest(path=label, only_generic=True), switch(ON), self.assertLogs('cj_usage.audit', level='INFO') as logs:
                tools = Tools()
                events = run(Worker(tools), publisher(Repository(only)))
                self.assertEqual([kind for kind, _ in events], ['text_delta', 'completed'])
                self.assertEqual(tools.calls, [])
                self.assertIn('reason=no_new_places skipped_generic=5', '\n'.join(logs.output))

    def test_a_run_profile_with_a_2000_tool_limit_checks_or_skips_cleanly_and_completes(self):
        # Opus re-review of #2244 P2-2: deploy/local.py and deploy/hk/runtime_check.py give tools 2000 characters.
        from cj_api.real_services import RealTools

        class Profiled(Worker):
            def __init__(self, tool_limit):
                super().__init__(tools=RealTools.__new__(RealTools))
                self.tools.services = SimpleNamespace(national_subjects=frozenset({SUBJECT}), require_scope=lambda scope: None)
                self.budget_exit = SimpleNamespace(output_limits=dict(model=2000, tool=tool_limit, memory=2000))
                self.streams = []

            def _registered_stream(self, binding, key, registration, argument):
                self.streams.append(key)
                yield json.dumps([dict(id='B000A8UIN8', name=argument.search.keyword, location='116.397026,39.918058',
                                       address=None)])
        for tool_limit, prepared, state in ((2000, 2, 'matched'), (1999, 0, 'unverified')):
            for label, run in PATHS:
                with self.subTest(tool_limit=tool_limit, path=label), switch(ON):
                    worker = Profiled(tool_limit)
                    events = run(worker, publisher())
                    self.assertEqual([kind for kind, _ in events], ['text_delta', 'effect_committed', 'completed'])
                    self.assertEqual(len(worker.streams), prepared)          # 1999: no operation prepared at all
                    self.assertEqual({r['place_check']['state'] for r in pc.read_effect(events[1][1])['checks']}, {state})

    def test_an_unsaved_plan_is_not_checked(self):
        class Unsaved(Worker):
            def _draft(self, binding, state, *args):
                return state, None
        tools = Tools()
        with switch(ON):
            events = run_calendar(Unsaved(tools), publisher())
        self.assertEqual(tools.calls, [])
        self.assertFalse(any(value.startswith(pc.EFFECT) for _, value in events))


class Timeline(unittest.TestCase):
    def test_the_timeline_row_is_byte_identical_with_and_without_the_effect(self):
        value = pc.effect('trip-run-0', 2, [dict(item_id='d1-a', place_check=pc.matched(PALACE, '2026-12-02T06:30:05Z'))])
        item = TimelineMessage('plan-message', 'run-1', 3, '帮我规划北京两天', 'zh')
        base = ('lio_trip_bound.1', 'lio_planning_needs_bound.1')
        for declared in (False, 'plan-memory', 'rich'):
            for effects in (base, ()):
                with self.subTest(declared=declared, effects=effects):
                    def row(extra):
                        state = SimpleNamespace(status='completed', text='行程已经保存好了。', draft_outcome=None,
                                                effects=effects + extra, budget_exhausted_stage='none', sequence=9)
                        return _json(_message(item, state, declared=declared)).body
                    self.assertEqual(row((value,)), row(()))


if __name__ == '__main__':
    unittest.main()
