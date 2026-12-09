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


if __name__ == '__main__':
    unittest.main()
