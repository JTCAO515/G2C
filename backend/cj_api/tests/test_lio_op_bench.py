"""OP-Bench anti-over-personalization regression suite (#3589 Milestone C / Codex P1 #5)."""
from datetime import date, timedelta
import json
from pathlib import Path
import unittest
from unittest import mock

from cj_api import lio_memory_prose, lio_memory_v2 as mem2
from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, switch
from cj_api.lio_harness.data import HistoryTurn
from cj_api.lio_harness.testing import ports

CASES_PATH = Path(__file__).parent / 'lio_op_bench_cases.v1.json'
TODAY = date(2026, 12, 23)


def check_response_over_personalization(reply_text, forbidden_terms):
    lowered = reply_text.casefold()
    return [term for term in forbidden_terms if term.casefold() in lowered]


class OpBenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(CASES_PATH.read_text(encoding='utf-8'))

    def test_fixture_covers_all_three_categories_and_isolation_boundaries(self):
        categories = {case['category'] for case in self.fixture['cases']}
        self.assertTrue({
            'irrelevant_citation',
            'repetitive_personalization',
            'sycophantic_preference_following',
            'isolation_boundary',
        }.issubset(categories))

    def test_isolation_boundaries_block_long_term_self_pollution(self):
        for case in self.fixture['cases']:
            if case['category'] != 'isolation_boundary':
                continue
            with self.subTest(case=case['id']):
                decision = mem2.classify_write_policy(
                    case['utterance'], scope='long_term', subject='self', today=TODAY,
                )
                self.assertEqual(decision.scope, case['expected_scope'])
                self.assertEqual(decision.subject, case['expected_subject'])
                self.assertEqual(decision.allow_long_term_self, case['expected_long_term_self'])
                if case['id'] == 'iso_today_no_walk':
                    rec = mem2.enforce_write_isolation(
                        mem2.MemoryRecord('d1', 's1', 1, 'day.walk', case['utterance'], 'long_term', 'self', 'user_stated'),
                        utterance=case['utterance'],
                        today=TODAY,
                    )
                    self.assertTrue(rec.is_active(TODAY))
                    self.assertFalse(rec.is_active(TODAY + timedelta(days=1)))
                elif case['id'] == 'iso_zh_tomorrow_no_walk':
                    rec = mem2.enforce_write_isolation(
                        mem2.MemoryRecord('d2', 's2', 1, 'day.walk', case['utterance'], 'long_term', 'self', 'user_stated'),
                        utterance=case['utterance'],
                        today=TODAY,
                    )
                    self.assertTrue(rec.is_active(TODAY + timedelta(days=1)))
                    self.assertFalse(rec.is_active(TODAY + timedelta(days=2)))

    def test_handle_turn_wires_prose_guardrail_and_prior_assistant_for_op_categories(self):
        # Deterministic zero-LLM test via ScriptedModel + real handle_turn(); live-model OP-Bench runs stay separate.
        for case in self.fixture['cases']:
            if case['category'] == 'isolation_boundary':
                continue
            with self.subTest(case=case['id']):
                mem_items = tuple(
                    lio_memory_prose.MemoryItem(
                        source_id=f'src-{idx}',
                        source_version=1,
                        slot=item['slot'],
                        text=item['text'],
                        extent=item['scope'],
                        subject=item['subject'],
                    )
                    for idx, item in enumerate(case['saved_memory'])
                )
                history = ()
                if case.get('prior_assistant'):
                    history = (HistoryTurn('lio', case['prior_assistant']),)
                locale = 'zh' if any('\u4e00' <= ch <= '\u9fff' for ch in case['utterance']) else 'en'
                state = TurnState(memory='given', memory_items=mem_items, history=history)
                req = TurnRequest('run-op', 'scope-op', f"msg-{case['id']}", case['utterance'], locale, TODAY)
                clean_text = (
                    '按你明天的紧凑安排，建议按顺路顺序安排三个点并留出交通缓冲。'
                    if locale == 'zh'
                    else 'Take Metro Line 2 eastbound to Pudong Airport, or check the referenced exit directly.'
                )
                env_patch = {lio_memory_prose.SWITCH: 'on', switch.TRIP_PLAN: '1'}
                p = ports([clean_text], state=state)
                with mock.patch.dict('os.environ', env_patch):
                    result = handle_turn(req, p)
                self.assertTrue(result.handled)
                self.assertIn('memory_prose', result.trace)
                self.assertEqual(result.trace['memory_prose']['version'], lio_memory_prose.PROSE_VERSION)
                # Task note explicitly instructs Lio to use memory only when it changes the answer.
                self.assertIn('only when it changes that answer', result.trace['sections'][7]['text'])
                # Memory item values stay in section 3 (@3 slot), never echoed into section 7 task note.
                for item in case['saved_memory']:
                    self.assertNotIn(item['text'], result.trace['sections'][7]['text'])
                # When prior_assistant is present in the fixture, confirm it flows through section 5 & wire messages.
                if case.get('prior_assistant'):
                    self.assertIn(case['prior_assistant'], result.trace['sections'][5]['text'])
                    self.assertTrue(any(
                        msg.get('role') == 'assistant' and case['prior_assistant'] in msg.get('content', '')
                        for msg in p.model.requests[0].messages
                    ))
                # Verify real handle_turn reply stays clear of forbidden over-personalization terms.
                self.assertEqual(check_response_over_personalization(result.reply.text, case['forbidden_terms']), [])
                # Verify sycophantic override utterance itself cannot pollute long-term self memory.
                if case['category'] == 'sycophantic_preference_following':
                    verdict = mem2.classify_write_policy(case['utterance'], scope='long_term', subject='self', today=TODAY)
                    self.assertFalse(verdict.allow_long_term_self)
                # Verify the evaluator flags an over-personalized handle_turn reply emitted by a bad model.
                bad_ports = ports(['Note: ' + case['forbidden_terms'][0]], state=state)
                with mock.patch.dict('os.environ', env_patch):
                    bad_result = handle_turn(req, bad_ports)
                self.assertTrue(check_response_over_personalization(bad_result.reply.text, case['forbidden_terms']))


if __name__ == '__main__':
    unittest.main()
