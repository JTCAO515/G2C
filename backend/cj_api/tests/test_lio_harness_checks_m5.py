"""#2656: L1 offline closeout for M-5 output checks, write idempotency/reconciliation, and model-input ID isolation."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timezone
import io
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

    def test_summarize_traces_multi_attempt_mixed_modes_and_sample_priority(self):
        multi_attempt = {
            'attempts': [
                {'checks': [verify.trace_entry(verify.CheckResult(
                    'write_claims',
                    (checks.Problem('unbacked_write', 'bad', quote='SECRET_ATTEMPT_0'),),
                    'enforce',
                ))]},
                {'checks': [verify.trace_entry(verify.CheckResult('write_claims', (), 'enforce'))]},
            ],
            'expected_block': {'write_claims': True},
        }
        mixed_observe = {
            'checks': [verify.trace_entry(verify.CheckResult('write_claims', (), 'observe'))],
            'expected_block': {'write_claims': False},
        }
        summary = checks_report.summarize_traces([multi_attempt, mixed_observe])
        wc = summary['checks']['write_claims']
        self.assertEqual(wc['mode'], 'mixed')
        self.assertEqual(wc['modes'], ['enforce', 'observe'])
        # Attempt level: attempt 0 TP, attempt 1 FN, mixed_observe TN.
        self.assertEqual((wc['total'], wc['true_positives'], wc['false_negatives'], wc['true_negatives']), (3, 1, 1, 1))
        self.assertEqual(wc['false_negative_rate'], 0.5)
        # Turn level: multi_attempt triggered on attempt 0 -> TP=1, FN=0; mixed_observe -> TN=1.
        tm = wc['turn_metrics']
        self.assertEqual((tm['total'], tm['triggered'], tm['true_positives'], tm['false_negatives'], tm['true_negatives']),
                         (2, 1, 1, 0, 1))
        self.assertEqual(tm['false_negative_rate'], 0.0)
        self.assertNotIn('SECRET_ATTEMPT_0', json.dumps(summary, ensure_ascii=False))

        # 55 early TPs must not evict later FP/FN rows when capped at _MAX_SAMPLES (50).
        tp_traces = [
            {
                'checks': [verify.trace_entry(verify.CheckResult(
                    'no_absolutes',
                    (checks.Problem('absolute_claim', 'tp', quote=f'TP_{i}'),),
                    'observe',
                ))],
                'expected_block': {'no_absolutes': True},
            }
            for i in range(55)
        ]
        later = [
            {
                'checks': [verify.trace_entry(verify.CheckResult(
                    'no_absolutes',
                    (checks.Problem('absolute_claim', 'fp', quote='FP_QUOTE'),),
                    'observe',
                ))],
                'expected_block': {'no_absolutes': False},
            },
            {
                'checks': [verify.trace_entry(verify.CheckResult('no_absolutes', (), 'observe'))],
                'expected_block': {'no_absolutes': True},
            },
        ]
        prio = checks_report.summarize_traces(tp_traces + later)['checks']['no_absolutes']
        self.assertEqual(len(prio['samples']), 50)
        self.assertEqual([s['outcome'] for s in prio['samples'][:2]], ['fp', 'fn'])
        self.assertEqual([s['trace_id'] for s in prio['samples'][:2]], ['trace-55', 'trace-56'])
        self.assertTrue(all(s['outcome'] == 'tp' for s in prio['samples'][2:]))

    def test_cli_json_and_traces_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            trace_file = tmp_path / 'traces.jsonl'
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

            out_cases = io.StringIO()
            with redirect_stdout(out_cases):
                self.assertEqual(checks_report.main(['--json']), 0)
            cases_payload = json.loads(out_cases.getvalue())
            self.assertEqual(cases_payload['summary']['total_false_positives'], 0)
            self.assertEqual(cases_payload['summary']['total_false_negatives'], 0)

            out_traces = io.StringIO()
            with redirect_stdout(out_traces):
                self.assertEqual(checks_report.main(['--traces', str(trace_file), '--json']), 0)
            raw_traces_out = out_traces.getvalue()
            self.assertNotIn('PRIVATE_QUOTE', raw_traces_out)
            traces_payload = json.loads(raw_traces_out)
            self.assertEqual(traces_payload['checks']['no_absolutes']['samples'][0]['quote_count'], 1)

            # Table output includes fn/block and fn%.
            out_table = io.StringIO()
            with redirect_stdout(out_table):
                self.assertEqual(checks_report.main(['--traces', str(trace_file)]), 0)
            table_text = out_table.getvalue()
            self.assertIn('fn/block', table_text)
            self.assertIn('fn%', table_text)
            self.assertNotIn('PRIVATE_QUOTE', table_text)

            # Pretty-printed single JSON object trace file.
            pretty_trace = tmp_path / 'pretty.json'
            pretty_trace.write_text(json.dumps(row, indent=2) + '\n', encoding='utf-8')
            out_pretty = io.StringIO()
            with redirect_stdout(out_pretty):
                self.assertEqual(checks_report.main(['--traces', str(pretty_trace), '--json']), 0)
            self.assertEqual(json.loads(out_pretty.getvalue())['total_traces'], 1)

            # JSON array trace file.
            array_trace = tmp_path / 'array.json'
            array_trace.write_text(json.dumps([row], indent=2), encoding='utf-8')
            out_array = io.StringIO()
            with redirect_stdout(out_array):
                self.assertEqual(checks_report.main(['--traces', str(array_trace), '--json']), 0)
            self.assertEqual(json.loads(out_array.getvalue())['total_traces'], 1)

            # Malformed inputs fail cleanly with exit code 1 and readable stderr.
            bad_files = {
                'missing': tmp_path / 'does-not-exist.jsonl',
                'bad_json': tmp_path / 'bad.json',
                'dup_key': tmp_path / 'dup.json',
                'non_obj_array': tmp_path / 'arr_num.json',
                'non_obj_jsonl': tmp_path / 'jsonl_str.jsonl',
            }
            bad_files['bad_json'].write_text('{\n  "checks": [\n}', encoding='utf-8')
            bad_files['dup_key'].write_text('{"checks": [], "checks": []}', encoding='utf-8')
            bad_files['non_obj_array'].write_text('[1, 2]', encoding='utf-8')
            bad_files['non_obj_jsonl'].write_text('"hello"\n', encoding='utf-8')
            for label, bad_path in bad_files.items():
                with self.subTest(bad_trace=label):
                    err = io.StringIO()
                    with redirect_stderr(err):
                        code = checks_report.main(['--traces', str(bad_path)])
                    self.assertEqual(code, 1)
                    self.assertTrue(err.getvalue().startswith('error: '), err.getvalue())

            bad_cases_missing = tmp_path / 'cases_missing.json'
            bad_cases_missing.write_text('{}', encoding='utf-8')
            bad_cases_dup = tmp_path / 'cases_dup.json'
            bad_cases_dup.write_text('{"cases": [], "cases": []}', encoding='utf-8')
            for label, bad_path in (('missing_cases', bad_cases_missing), ('dup_cases', bad_cases_dup)):
                with self.subTest(bad_cases=label):
                    err = io.StringIO()
                    with redirect_stderr(err):
                        code = checks_report.main(['--cases', str(bad_path)])
                    self.assertEqual(code, 1)
                    self.assertTrue(err.getvalue().startswith('error: '), err.getvalue())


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
            'See https://other.example/notes?v=1#memory_id=456',
            'See https://other.example/notes?v=1#TRIP_ID=456',
            'See https://other.example/notes?v=1#tripId=456',
            'See https://other.example/notes?v=1#actionUuid',
            'See https://other.example/notes?v=1#a3f9c2e1b7d40912',
            'See https://other.example/notes?v=1#3f2a9c1b-7d4e-4f6a-9b1c-123456789012',
            'See https://other.example/notes?v=1#3f2a9c1b-7d4e-4f6a-9b1c-abcdefabcdef',
            'See https://other.example/items/a3f9c2e1b7d40912',
            f'链接https://other.example/{REQUEST.run_id}/view请查看',
            'Your TRIP_ID is 123.',
            '您的eventId是evt123。',
        )
        for text in blocked:
            with self.subTest(blocked=text):
                found = checks.internal_ids(Draft(text), REQUEST, TurnState(), route, ())
                self.assertEqual([p.code for p in found], ['internal_id'], text)

        # URL with query parameter stays one sentence, hits URL branch, and keeps the full quote.
        query_text = 'See https://other.example/buy?trip_id=abc123 for details.'
        self.assertEqual(checks.sentences(query_text), [query_text])
        query_found = checks.internal_ids(Draft(query_text), REQUEST, TurnState(), route, ())
        self.assertEqual([p.code for p in query_found], ['internal_id'])
        self.assertEqual(query_found[0].quote, query_text)
        self.assertIn('"trip_id"', query_found[0].message)

        # verify() blocks ?v=1#... internal IDs and sourced skips them instead of double reporting.
        for text in (
            'See https://other.example/notes?v=1#memory_id=456',
            'See https://other.example/notes?v=1#3f2a9c1b-7d4e-4f6a-9b1c-123456789012',
        ):
            with self.subTest(verify_url=text):
                by_key = {r.key: r for r in verify.verify(Draft(text), REQUEST, TurnState(), route, ())}
                self.assertFalse(by_key['no_internal_ids'].passed)
                self.assertTrue(by_key['sourced'].passed)

        allowed = (
            'See https://www.nia.gov.cn/n741440/n741577/c1829757/content.html',
            'See https://www.ecb.europa.eu/stats/policy_and_exchange_rates/html/index.en.html',
            'See https://other.example/buy?policy_and_exchange_rates=1',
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
            ('Entry isn’t guaranteed.', ()),
            ('It doesn’t always work.', ()),
            ('Entry cannot be guaranteed.', ()),
            ('It is not always open.', ()),
            ('听说不一定能买到票。', ()),
            ('没保证有票。', ()),
            ('没说不用预约。', ()),
            ('不能说一定能进。', ()),
            ('不会一直全天开放。', ()),
            ('不确定一定能买到。', ()),
            ('他说不保证有票。', ()),
            ('The shop is open 24 hours.', ('{"hours":"open 24 hours"}',)),
        ):
            with self.subTest(allowed=text, evidence=evidence):
                self.assertEqual(checks.no_absolutes(Draft(text, evidence=evidence), REQUEST, TurnState(), route, ()), ())

        for text, evidence in (
            ('不能不保证。', ()),
            ('并不是不保证。', ()),
            ('并非不保证有票。', ()),
            ('无不保证有票。', ()),
            ('不得不全天开放。', ()),
            ('莫非全天开放？', ()),
            ('除非保证有票，否则别去。', ()),
            ('全天开放。', ('景区09:00-17:00开放，并非全天开放',)),
            ('保证有票。', ('没保证有票',)),
            ('不用预约。', ('没说不用预约',)),
            ('一定能进。', ('不能说一定能进',)),
            ('全天开放。', ('不会一直全天开放',)),
            ('一定能进。', ('不确定一定能进',)),
            ('保证有票。', ('他说不保证有票',)),
            ('It is always open.', ('It is not always open.',)),
            ('It is open 24 hours.', ('not open 24 hours',)),
            ('It is open every day.', ('It is not necessarily open every day.',)),
            ('It is open 24 hours.', ('It is no longer open 24 hours.',)),
            ('Entry is guaranteed.', ('Entry cannot be guaranteed.',)),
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
