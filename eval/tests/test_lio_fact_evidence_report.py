import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.lio_fact_evidence_report import main, report  # noqa: E402

ROWS = (
    dict(id='a', locale='zh', answer='故宫8:30开门，门票60元。', tools=['{"opentime": "08:30-17:00", "cost": "60"}']),
    dict(id='b', locale='zh', answer='门票80元。', tools=['{"cost": "60"}']),
    dict(id='c', locale='en', answer='Call 12367 for visa questions.', cards=['Immigration hotline 12367.']),
    dict(id='d', locale='en', answer='It opens at 10am and costs ¥40.', said=['Is it open at 10am?']),
)


class Report(unittest.TestCase):
    def test_counts_rate_and_a_seeded_sample(self):
        result = report(ROWS, sample=5)
        self.assertEqual((result['answers'], result['fired'], result['trigger_rate']), (4, 2, 0.5))
        self.assertEqual(result['by_locale'], dict(en=dict(answers=2, fired=1), zh=dict(answers=2, fired=1)))
        self.assertEqual(result['by_kind'], dict(money=2))
        self.assertEqual({entry['id'] for entry in result['sample']}, {'b', 'd'})
        self.assertTrue(all(entry['true_positive'] is None for entry in result['sample']))
        self.assertEqual(report(ROWS, sample=1)['sample'], report(ROWS, sample=1)['sample'])
        self.assertIsNone(report(())['trigger_rate'])

    def test_command_line(self):
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8') as handle:
            handle.write('\n'.join(json.dumps(row, ensure_ascii=False) for row in ROWS) + '\n\n')
        out = StringIO()
        with redirect_stdout(out):
            main([handle.name, '--kinds', 'time'])
        Path(handle.name).unlink()
        self.assertEqual(json.loads(out.getvalue())['fired'], 0)


class E2Rows(unittest.TestCase):
    """#2864 review, non-blocking 7: request files are looked up under the row's group, preferring the run it was seeded
    from; missing files are counted apart from program answers, and two candidates are an error."""

    def write(self, root, path, content):
        path = Path(root, path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')

    def test_lookup_counts_and_ambiguity(self):
        from collections import Counter
        from eval.lio_fact_evidence_report import e2_rows
        request = dict(messages=[dict(role='tool', content='{"cost": "60"}'), dict(role='user', content='门票多少？')])
        rows = [dict(dialogue='d', rep=1, session='s1', turn='t1', answer='门票80元。', model_inputs=['model-inputs/a.0.json'],
                     seeded_from='old@abc'),
                dict(dialogue='d', rep=1, session='s1', turn='t2', answer='好的。'),
                dict(dialogue='d', rep=1, session='s1', turn='t3', answer='好。', model_inputs=['model-inputs/gone.0.json'])]
        with tempfile.TemporaryDirectory() as root:
            self.write(root, 'new/hk-live/results.jsonl', '\n'.join(json.dumps(row, ensure_ascii=False) for row in rows))
            self.write(root, 'old/hk-live/s4/model-inputs/a.0.json', request)          # runner slot s4, not session s1
            self.write(root, 'other/main-default/s1/model-inputs/a.0.json', dict(messages=[]))  # another group
            skipped = Counter()
            found = e2_rows(Path(root, 'new/hk-live/results.jsonl'), root, skipped)
            self.assertEqual([(row['answer'], row['tools']) for row in found], [('门票80元。', ['{"cost": "60"}'])])
            self.assertEqual(skipped, Counter(program_answer=1, request_files_missing=1))
            self.write(root, 'old/hk-live/s5/model-inputs/a.0.json', request)
            with self.assertRaises(ValueError):
                e2_rows(Path(root, 'new/hk-live/results.jsonl'), root)


if __name__ == '__main__':
    unittest.main()
