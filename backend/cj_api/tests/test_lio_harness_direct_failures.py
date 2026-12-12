"""#2655: replay the public 12-08 failures at the worker boundary, with scripted faults.

These are the original questions, not the original replies or diagnoses. The stub
delivers model turns, so this cannot prove that an empty *wire* response reaches
the harness. A handoff to the old chain isn't a successful answer either.
"""
from pathlib import Path
import sys
import unittest

from cj_agent.provider import ProviderUnknown
from cj_api.lio_harness import loop, tools
from cj_api.lio_harness.testing import ListTrace
from cj_api.lio_harness_host import memory_intent
from test_lio_harness_host import Legacy, Worker, call, run

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from eval.multiturn import cases  # noqa: E402
from eval.multiturn.checks import run_code_check  # noqa: E402


def direct_failures():
    dialogues = cases.select(cases.load(['five_travelers']), splits=('optimize', 'validate'))
    for dialogue in dialogues:
        for session in dialogue['sessions']:
            previous = []
            for turn in session['turns']:
                ref = turn['reference']['20261208']
                # ft-03 also used FAIL for wrong answers. Only generation failures belong here.
                if ref['judgment'] in ('无正文', '无完整答复', '未完成') or 'App生成失败' in ref['issues']:
                    yield (dialogue['id'], session['id'], turn['id']), turn, tuple(previous)
                previous.append(turn['user'])


class DirectFailures(unittest.TestCase):
    def test_tool_failure_then_rejected_drafts_use_one_retry_and_one_lookup(self):
        declined = {('ft-01', 's3', 't23'), ('ft-01', 's5', 't32'),  # plan
                    ('ft-02', 's2', 't14'), ('ft-04', 's2', 't09')}  # memory commands
        questions = list(direct_failures())
        handled = {('ft-01', 's2', 't15'), ('ft-01', 's3', 't18'), ('ft-01', 's5', 't37'),
                   ('ft-02', 's1', 't03'), ('ft-02', 's4', 't27'), ('ft-02', 's6', 't37'),
                   ('ft-03', 's4', 't30'), ('ft-03', 's5', 't39'),
                   ('ft-04', 's2', 't10'), ('ft-04', 's4', 't30')}
        self.assertCountEqual([key for key, _, _ in questions], handled | declined)
        for key, turn, history in questions:
            with self.subTest(question=key):
                # Try the same failed lookup again on the retry, then leak an internal ID.
                malformed = call('visitor_fact', [], id='bad_args')
                first = call('visitor_fact', {'topic': 'payment'})
                again = call('visitor_fact', {'topic': 'payment'}, id='call_2')
                worker = Worker([[malformed, first], '', [again], 'Reference 3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c.'],
                                tools_table={'tool.visitor_fact': ProviderUnknown('unavailable')})
                trace = ListTrace()
                result = run(turn['user'], worker, Legacy(texts=history), locale=turn['locale'],
                             memory_intent=memory_intent, trace=trace)
                if key in declined:
                    self.assertEqual([args[3] for args in result.legacy.executed], [turn['user']])
                    self.assertEqual((worker.operations, worker.events), ([], []))
                    continue

                self.assertEqual(result.legacy.executed, [])
                record, = trace.records
                self.assertEqual((record['outcome'], len(record['attempts'])), ('conservative', 2))
                self.assertEqual(record['conservative_tier'], 'official' if key == ('ft-01', 's2', 't15') else 'plain')
                self.assertEqual([name for _, name, _ in worker.operations],
                                 ['model.tool_turn', 'tool.visitor_fact', 'model.tool_turn', 'model.tool_turn', 'model.tool_turn'])
                models = [arg for _, name, arg in worker.operations if name == 'model.tool_turn']
                self.assertEqual([m['content'] for m in models[1].messages[-2:]],
                                 [loop.BAD_ARGUMENTS, tools.upstream_failed('visitor_fact')])
                self.assertIn('answer was empty', models[2].messages[-1]['content'])
                self.assertEqual(models[3].messages[-1]['content'], loop.FAILED_BEFORE)
                self.assertIn('internal_id', [code for check in record['attempts'][1]['checks']
                                              for code in check['codes']])
                self.assertEqual([kind for kind, _ in worker.events if kind != 'effect_committed'],
                                 ['text_delta', 'completed'])
                answer, = [value for kind, value in worker.events if kind == 'text_delta']
                for fn in ('non_empty', 'no_internal_ids'):
                    passed, detail = run_code_check({'fn': fn}, answer)
                    self.assertTrue(passed, detail)
