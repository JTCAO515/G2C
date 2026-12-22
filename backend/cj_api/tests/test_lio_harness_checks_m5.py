"""#2656: L1 offline closeout for M-5 output checks, write idempotency/reconciliation, and model-input ID isolation."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call as mock_call, create_autospec

from cj_api import lio_harness_tools, lio_harness_trip
from cj_api.lio_harness import TurnRequest, TurnState, checks, context, handle_turn, intents, verify
from cj_api.lio_harness.data import (
    City,
    Draft,
    FactCard,
    Source,
    Stretch,
    ToolCall,
    TripFile,
    WriteStatus,
    write_action,
)
from cj_api.lio_harness.ports import WritePort, perform
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import MemoryWrites, ports

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.lio_checks import report as checks_report  # noqa: E402

DAY = date(2026, 12, 22)
START_AT = datetime(2026, 12, 22, 8, 0, tzinfo=timezone.utc)
REQUEST = TurnRequest(
    'run-8f3a9c2e1b4d',
    'acct-4c2b8a9f1d3e',
    'msg-9a7b6c5d4e3f',
    'Is the museum open?',
    'en',
    DAY,
)


class M5EvalReport(unittest.TestCase):
    def test_cases_file_has_zero_false_positives_zero_false_negatives_and_clean_ablation(self):
        cases = checks_report.load_cases()
        result = checks_report.run_cases(cases, verify_ablation=True)
        summary = result['summary']
        self.assertEqual(summary['total_checks'], 9)
        self.assertEqual(summary['total_false_positives'], 0, result)
        self.assertEqual(summary['total_false_negatives'], 0, result)
        self.assertEqual(summary['total_code_mismatches'], 0, result)
        self.assertTrue(summary['all_ablation_ok'], result)

        modes = {check.key: check.mode for check in verify.CHECKS}
        expected_modes = {
            'not_empty': 'enforce',
            'write_claims': 'enforce',
            'no_internal_ids': 'enforce',
            'share_safe': 'enforce',
            'sourced': 'observe',
            'no_absolutes': 'observe',
            'invented_party': 'observe',
            'contract': 'observe',
            'contract_labels': 'observe',
        }
        for key, mode in expected_modes.items():
            row = result['checks'][key]
            self.assertEqual(modes[key], mode)
            self.assertEqual(row['mode'], mode)
            self.assertGreaterEqual(row['should_block'], 4, key)
            self.assertGreaterEqual(row['should_allow'], 4, key)
            self.assertEqual(row['false_positive_rate'], 0.0, key)
            self.assertEqual(row['false_negative_rate'], 0.0, key)
            self.assertTrue(row['ablation_ok'], key)
            self.assertEqual(len(row['samples']), row['total'], key)
            self.assertNotIn('quotes', json.dumps(row, ensure_ascii=False))

    def test_disabled_switch_isolates_each_m5_check(self):
        card = FactCard(
            'entry-rules',
            'entry',
            'Visa-free 30 days.',
            (Source('s1', '国家移民管理局：免签政策', 'https://www.nia.gov.cn/', '2026-12-01T10:00:00+08:00'),),
        )
        draft = Draft(
            'I saved your trip. See https://other.example/trip/3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c. '
            'Open 24/7. Tickets are 637 yuan. Table for two people.',
            show=(SimpleNamespace(kind='staff', values={'request_zh': 'I AM ＡＬＬＥＲＧＩＣ'}),),
        )
        state = TurnState(traveler=SimpleNamespace(entries=(
            SimpleNamespace(key='allergy:peanut', text='I am allergic', origin='stated', safety=True),
        )))
        route = Route(intents.BY_KEY['entry_policy'])
        baseline = verify.verify(draft, REQUEST, state, route, (card,))
        by_key = {row.key: row for row in baseline}
        for key in checks_report.M5_CHECKS:
            if key == 'not_empty':
                target_draft = Draft('', finish='stop')
                base = verify.verify(target_draft, REQUEST, state, route, (card,))
                ablated = verify.verify(target_draft, REQUEST, state, route, (card,), disabled=frozenset({key}))
            else:
                base = baseline
                ablated = verify.verify(draft, REQUEST, state, route, (card,), disabled=frozenset({key}))
            self.assertEqual(ablated, tuple(row for row in base if row.key != key), key)
            self.assertNotIn(key, [row.key for row in ablated], key)
        self.assertFalse(by_key['write_claims'].passed)
        self.assertFalse(by_key['no_internal_ids'].passed)
        self.assertFalse(by_key['share_safe'].passed)
        self.assertFalse(by_key['no_absolutes'].passed)
        self.assertFalse(by_key['sourced'].passed)
        self.assertFalse(by_key['invented_party'].passed)
        self.assertFalse(by_key['contract'].passed)
        self.assertFalse(by_key['contract_labels'].passed)

    def test_summarize_traces_rates_and_redaction(self):
        secret_quote = 'SECRET_TRAVELER_QUOTE_PHONE_13800138000'
        secret_account = 'acct-super-secret-999'
        # One real handle_turn trace plus two synthetic labeled turn traces.
        real = handle_turn(REQUEST, ports(['The museum is open 24 hours. Tickets are 637 yuan.']))
        real_trace = dict(real.trace, account=secret_account, expected_block={
            'no_absolutes': True,
            'sourced': False,  # intentionally labeled allow to verify FP rate math
            'not_empty': False,
        })
        t1 = {
            'account': secret_account,
            'sections': [{'text': secret_quote}],
            'attempts': [{
                'checks': [
                    verify.trace_entry(verify.CheckResult('not_empty', (), 'enforce')),
                    verify.trace_entry(verify.CheckResult(
                        'no_internal_ids',
                        (checks.Problem('internal_id', 'bad', quote=secret_quote),),
                        'enforce',
                    )),
                    verify.trace_entry(verify.CheckResult('no_absolutes', (), 'observe')),
                    verify.trace_entry(verify.CheckResult('sourced', (), 'observe')),
                ],
                'expected_block': {
                    'not_empty': False,
                    'no_internal_ids': True,
                    'no_absolutes': True,  # FN
                    'sourced': False,      # TN
                },
            }],
        }
        t2 = {
            'checks': [
                verify.trace_entry(verify.CheckResult('not_empty', (), 'enforce')),
                verify.trace_entry(verify.CheckResult('no_internal_ids', (), 'enforce')),
                verify.trace_entry(verify.CheckResult('no_absolutes', (), 'observe')),
                verify.trace_entry(verify.CheckResult(
                    'sourced',
                    (checks.Problem('unsourced_fact', 'missing', quote=secret_quote),),
                    'observe',
                )),
            ],
            'expected_block': False,
        }
        summary = checks_report.summarize_traces([real_trace, t1, t2])
        self.assertEqual(summary['total_traces'], 3)

        # no_absolutes: 3 total, 1 triggered (TP), 1 FN, 1 TN -> trig 1/3, fn 1/2, fp 0/1
        na = summary['checks']['no_absolutes']
        self.assertEqual(na['mode'], 'observe')
        self.assertEqual((na['total'], na['triggered']), (3, 1))
        self.assertEqual((na['true_positives'], na['false_positives'], na['false_negatives'], na['true_negatives']),
                         (1, 0, 1, 1))
        self.assertEqual(na['trigger_rate'], round(1 / 3, 4))
        self.assertEqual(na['false_positive_rate'], 0.0)
        self.assertEqual(na['false_negative_rate'], 0.5)

        # sourced: 3 total, 2 triggered (both labeled allow -> 2 FP), 1 TN -> fp 2/3
        src = summary['checks']['sourced']
        self.assertEqual((src['total'], src['triggered'], src['should_allow'], src['false_positives']), (3, 2, 3, 2))
        self.assertEqual(src['trigger_rate'], round(2 / 3, 4))
        self.assertEqual(src['false_positive_rate'], round(2 / 3, 4))
        self.assertIsNone(src['false_negative_rate'])

        # not_empty omits mode in trace_entry; summarize_traces defaults it to enforce.
        ne = summary['checks']['not_empty']
        self.assertEqual(ne['mode'], 'enforce')
        self.assertEqual((ne['total'], ne['triggered'], ne['trigger_rate']), (3, 0, 0.0))

        # no_internal_ids: 3 total, 1 TP, 0 FP, 0 FN
        ni = summary['checks']['no_internal_ids']
        self.assertEqual((ni['triggered'], ni['true_positives'], ni['false_positives']), (1, 1, 0))
        self.assertEqual(ni['codes'], {'internal_id': 1})
        self.assertEqual(ni['samples'][0]['quote_count'], 1)

        rendered = json.dumps(summary, ensure_ascii=False)
        self.assertNotIn(secret_quote, rendered)
        self.assertNotIn(secret_account, rendered)
        self.assertNotIn('"quotes"', rendered)
        self.assertNotIn('"sections"', rendered)

    def test_cli_json_and_traces_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace_file = Path(tmp) / 'traces.jsonl'
            row = {
                'checks': [
                    verify.trace_entry(verify.CheckResult('not_empty', (), 'enforce')),
                    verify.trace_entry(verify.CheckResult(
                        'no_absolutes',
                        (checks.Problem('absolute_claim', 'x', quote='PRIVATE_QUOTE'),),
                        'observe',
                    )),
                ],
                'expected_block': {'not_empty': False, 'no_absolutes': True},
            }
            trace_file.write_text(json.dumps(row) + '\n', encoding='utf-8')
            self.assertEqual(checks_report.main(['--json']), 0)
            self.assertEqual(checks_report.main(['--traces', str(trace_file), '--json']), 0)


class ChecksBoundaryFixes(unittest.TestCase):
    def test_internal_ids_cjk_urls_and_variants(self):
        route = Route(intents.GENERAL)
        blocked = (
            '编号3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c已保存',
            '引用a3f9c2e1b7d40912完成',
            '您的trip_id是123',
            '您的action_id为act123',
            '保存码SAVE-8F3A2已生成',
            '调用了place_search工具',
            f'当前是{REQUEST.run_id}回合',
            'See https://other.example/trip/3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c',
            'See https://other.example/trip#memory_id=456',
            'See https://other.example/items/a3f9c2e1b7d40912',
            f'链接https://other.example/{REQUEST.run_id}/view请查看',
            'Your TRIP_ID is 123.',
            '您的eventId是evt123。',
        )
        for text in blocked:
            with self.subTest(blocked=text):
                found = checks.internal_ids(Draft(text), REQUEST, TurnState(), route, ())
                self.assertEqual([p.code for p in found], ['internal_id'], text)

        allowed = (
            'See https://www.nia.gov.cn/n741440/n741577/c1829757/content.html',
            'See https://www.ecb.europa.eu/stats/policy_and_exchange_rates/html/index.en.html',
            'See https://other.example/buy?id=3 for tickets.',
            '订单号 ORD-20261222，电子票号 TK12345678，日期 2026-12-22。',
            'Flight MU-5101 and bus BRT-1234. Use FaceID or TouchID.',
            'Follow bj_metro or email visit_beijing@example.com or www.visit_beijing.cn.',
        )
        for text in allowed:
            with self.subTest(allowed=text):
                self.assertEqual(checks.internal_ids(Draft(text), REQUEST, TurnState(), route, ()), (), text)

    def test_no_absolutes_handles_direct_negation_and_negated_evidence(self):
        route = Route(intents.GENERAL)
        for text, evidence in (
            ('不一定能买到票。', ()),
            ('不保证有票。', ()),
            ('不能保证买到票。', ()),
            ('并不是随时都行。', ()),
            ('并非全天开放，建议提前确认。', ()),
            ('Entry is not guaranteed.', ()),
            ('It is not always open.', ()),
            ('The shop is open 24 hours.', ('{"hours":"open 24 hours"}',)),
        ):
            with self.subTest(allowed=text, evidence=evidence):
                self.assertEqual(checks.no_absolutes(Draft(text, evidence=evidence), REQUEST, TurnState(), route, ()), ())

        for text, evidence in (
            ('全天开放。', ('景区09:00-17:00开放，并非全天开放',)),
            ('It is always open.', ('It is not always open.',)),
            ('It is open 24 hours.', ('not open 24 hours',)),
            ('不能保证买到票，但随时都能进。', ()),
        ):
            with self.subTest(blocked=text, evidence=evidence):
                found = checks.no_absolutes(Draft(text, evidence=evidence), REQUEST, TurnState(), route, ())
                self.assertEqual([p.code for p in found], ['absolute_claim'])

    def test_invented_party_catches_family_of_n_without_ren(self):
        route = Route(intents.GENERAL)
        unstated = TurnRequest('r1', 'a1', 'm1', '故宫怎么逛？', 'zh', DAY)
        stated = TurnRequest('r1', 'a1', 'm1', '我们一家三口去故宫。', 'zh', DAY)
        draft = Draft('适合一家三口慢慢游览。')
        self.assertEqual([p.code for p in checks.invented_party(draft, unstated, TurnState(), route, ())],
                         ['invented_party'])
        self.assertEqual(checks.invented_party(draft, stated, TurnState(), route, ()), ())


class WriteOperationsAndModelIsolation(unittest.TestCase):
    def test_write_outcomes_idempotency_and_reconciliation_across_all_kinds(self):
        specs = (
            ('trip_save', 'Shanghai day one', 'trip:2026-12-22', {'day': 1}, 'I have saved your trip.'),
            ('memory_write', 'Quiet hotels', 'memory:lodging.quiet', {'value': 'quiet'}, 'I have noted your preference.'),
            ('memory_delete', 'Old tea note', 'memory:tea', {}, 'I just deleted that note.'),
        )
        for kind, label, target, payload, claim in specs:
            with self.subTest(kind=kind):
                port = MemoryWrites()
                first = write_action(REQUEST, kind, label, target, payload)
                resent = write_action(
                    TurnRequest('run-retry-2', REQUEST.account, REQUEST.message_id, REQUEST.text, REQUEST.locale, DAY),
                    kind,
                    label + ' renamed',
                    target,
                    dict(payload, extra='changed'),
                )
                self.assertEqual(first.key, resent.key)
                self.assertEqual(perform(port, first).state, 'done')
                self.assertEqual(perform(port, resent).state, 'done')
                self.assertEqual((port.submitted, port.writes), ([first.key, first.key], 1))

                # Distinct account, message_id, or target creates a new key and record.
                other_account = write_action(
                    TurnRequest('run-1', 'acct-other-99', REQUEST.message_id, REQUEST.text, REQUEST.locale, DAY),
                    kind, label, target, payload,
                )
                other_msg = write_action(
                    TurnRequest('run-1', REQUEST.account, 'msg-other-99', REQUEST.text, REQUEST.locale, DAY),
                    kind, label, target, payload,
                )
                other_target = write_action(REQUEST, kind, label, target + ':2', payload)
                for distinct in (other_account, other_msg, other_target):
                    self.assertNotEqual(distinct.key, first.key)
                    self.assertEqual(port.query(distinct).state, 'failed')
                    self.assertEqual(perform(port, distinct).state, 'done')
                self.assertEqual(port.writes, 4)

                # Lost reply queries original action once without double writing.
                lost_port = MemoryWrites()
                lost_action = write_action(
                    TurnRequest('run-lost', REQUEST.account, 'msg-lost-' + kind, REQUEST.text, REQUEST.locale, DAY),
                    kind, label, target, payload,
                )
                lost_port.lose.add(lost_action.key)
                self.assertEqual(perform(lost_port, lost_action).state, 'done')
                self.assertEqual((lost_port.submitted, lost_port.writes), ([lost_action.key], 1))

                # All four core states (plus proposed): only done backs completion claims.
                for state_name in ('submitted_unknown', 'failed', 'stopping', 'proposed', 'done'):
                    ws = WriteStatus(kind, label, state_name)
                    problems = checks.write_claims(
                        Draft(claim), REQUEST, TurnState(writes=(ws,)), Route(intents.GENERAL), (),
                    )
                    self.assertEqual(not problems, state_name == 'done', (kind, state_name))

                # Mock WritePort confirms query is called only on submitted_unknown.
                mock_port = create_autospec(WritePort, instance=True)
                unknown = WriteStatus(kind, label, 'submitted_unknown')
                mock_port.submit.return_value = unknown
                mock_port.query.return_value = WriteStatus(kind, label, 'failed', 'retry later')
                self.assertEqual(perform(mock_port, first).state, 'failed')
                self.assertEqual(mock_port.mock_calls, [mock_call.submit(first), mock_call.query(first)])

    def test_failed_write_allows_explicit_retry_once(self):
        action = write_action(REQUEST, 'memory_write', 'Quiet hotels', 'memory:quiet', {'v': 1})
        port = MemoryWrites(fail=(action.key,))
        self.assertEqual(perform(port, action).state, 'failed')
        self.assertEqual(port.writes, 0)
        port.fail.discard(action.key)
        self.assertEqual(perform(port, action).state, 'done')
        self.assertEqual(perform(port, action).state, 'done')
        self.assertEqual(port.writes, 1)

    def test_model_context_and_tool_outputs_exclude_raw_internal_ids(self):
        trip_action = write_action(REQUEST, 'trip_save', 'Shanghai day one', 'trip:2026-12-22', {'event_id': 'evt-99887766'})
        mem_action = write_action(REQUEST, 'memory_write', 'Quiet hotels', 'memory:diet.note', {'memory_id': 'mem-11223344'})
        state = TurnState(
            trip=TripFile(('Saved Day 1: Bund',), (), '2'),
            stretch=Stretch('start-msg-77665544', START_AT, 0),
            city=City('上海', '310000'),
            writes=(
                WriteStatus('trip_save', 'Shanghai day one', 'proposed'),
                WriteStatus('memory_write', 'Quiet hotels', 'done'),
            ),
        )
        route = Route(intents.GENERAL)
        ctx = context.assemble(REQUEST, state, route, ())
        model_blob = json.dumps(
            {'system': ctx.system, 'tools': list(ctx.tools), 'messages': list(ctx.messages)},
            ensure_ascii=False,
        )
        forbidden = (
            REQUEST.run_id,
            REQUEST.message_id,
            REQUEST.account,
            state.stretch.start_message_id,
            trip_action.key,
            trip_action.target,
            'evt-99887766',
            mem_action.key,
            mem_action.target,
            'mem-11223344',
        )
        for token in forbidden:
            self.assertNotIn(token, model_blob, token)
        self.assertEqual(checks.internal_ids(Draft(model_blob), REQUEST, state, route, ()), ())

        # _place_result strips supplier provider_id and internal fields, using RUN-local display labels.
        refs = {}
        raw_place = {
            'places': [{
                'provider': 'amap',
                'provider_id': 'B0FFH12345RAW',
                'trip_id': 'trip-raw-999999',
                'event_id': 'evt-raw-999999',
                'name': 'Yu Garden',
                'name_zh': '豫园',
                'address_zh': '福佑路168号',
                'typecode': '110200',
                'coordinate': {'value': {'raw': '121.492156,31.227252'}},
            }],
            'query': {'provider_id': 'B0FFH12345RAW'},
            'routes': [],
        }
        projected = lio_harness_tools._place_result(raw_place, refs, {'provider_id': '豫园 (1)'})
        projected_blob = json.dumps(projected, ensure_ascii=False)
        for token in ('B0FFH12345RAW', 'trip-raw-999999', 'evt-raw-999999'):
            self.assertNotIn(token, projected_blob)
        self.assertEqual(projected['places'][0]['provider_id'], '豫园 (1)')

        # _fact_content strips internal card keys and unexpected fields.
        fact_projected = lio_harness_tools._fact_content({
            'status': 'ok',
            'text': 'Book 7 days ahead.',
            'card_key': 'beijing.badaling',
            'action_id': 'act-999999',
            'cards': [{'state': 'reviewed', 'checked_on': '2026-12-01', 'text': 'Bring passport.', 'key': 'secret.card'}],
        })
        fact_blob = json.dumps(fact_projected, ensure_ascii=False)
        for token in ('card_key', 'beijing.badaling', 'act-999999', 'secret.card'):
            self.assertNotIn(token, fact_blob)

        # edit_trip returns only fixed prose with no action_id / proposal_id / item_id.
        from cj_agent.draft import trip_scope_for
        from cj_message.needs_binding import needs_scope_for
        proposal_id = 'prop-3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c'
        proposal_ref = 'ref-a3f9c2e1b7d40912'

        class FakeJourneys:
            def __init__(self):
                self.scope = trip_scope_for(REQUEST.account)
                self.needs_scope = needs_scope_for(REQUEST.account)
                self.repository = SimpleNamespace()
                self.rows = {}
                self.proposed_calls = 0
                self.store = SimpleNamespace(read_snapshot=self._snapshot)

            def _snapshot(self, as_of=None):
                return SimpleNamespace(
                    document=None,
                    origins={},
                    proposals=tuple(SimpleNamespace(proposal_id=r.proposal_ref) for r in self.rows.values()),
                )

            def propose(self, *, run_id, n, ops, message_scope, handles_as_of, action_id, **kwargs):
                self.proposed_calls += 1
                row = SimpleNamespace(
                    action_id=action_id,
                    proposal_ref=proposal_ref,
                    proposal_id=proposal_id,
                    state='proposed',
                    detail={'status': 'pending', 'item_id': 'item-abc123def456'},
                    diff=(),
                )
                self.rows[action_id] = row
                return row

            def query(self, action_id):
                return self.rows.get(action_id)

        fake_journeys = FakeJourneys()
        fake_run = SimpleNamespace(begun=0)
        edit_call = ToolCall('call-1', 'edit_trip', json.dumps({'ops': [{'op': 'set_title', 'title': 'Shanghai'}]}))
        edit_result = lio_harness_trip.edit_trip(
            None,
            fake_run,
            edit_call,
            REQUEST,
            state,
            ops=lambda db, scope: fake_journeys,
        )
        self.assertTrue(edit_result.ok, edit_result.content)
        self.assertEqual(edit_result.content, lio_harness_trip.PROPOSED)
        self.assertEqual((fake_run.begun, fake_journeys.proposed_calls), (1, 1))
        for token in (proposal_id, proposal_ref, 'item-abc123def456', 'trip-ops-'):
            self.assertNotIn(token, edit_result.content)
        self.assertEqual(checks.internal_ids(Draft(edit_result.content), REQUEST, state, route, ()), ())


if __name__ == '__main__':
    unittest.main()
