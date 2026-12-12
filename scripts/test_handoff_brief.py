"""Offline checks for the handoff CLI. Never render into the checkout."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import handoff


class Brief(unittest.TestCase):
    def test_real_snapshot(self):
        data = json.loads((handoff.ROOT / 'docs/handoff.json').read_text(encoding='utf-8'))
        self.assertEqual(handoff.render(data), (handoff.ROOT / 'HANDOFF.md').read_text(encoding='utf-8'))
        for lane in ('A', 'B', 'C', 'C5', 'D', 'E', 'G', 'L', 'L2'):
            with self.subTest(lane=lane):
                output = handoff.brief(data, lane)
                self.assertIn(data['lastUpdated'], output)
                self.assertIn('docs/handoff.json', output)
                self.assertIn('origin/main', output)
                self.assertLess(len(output), 1200)

    def test_only_explicit_headers_and_exact_keys(self):
        data = dict(lastUpdated='then', acceptedIssue='Lane AB: other\n\nLane A当前事项',
                    activeWork=['Lane A1: wrong', 'mentions Lane A', '[历史] Lane A: old',
                                'Lane A: ' + '长' * 5000, 'Lane A: later'],
                    blockers=['Lane B: waits for Lane A', 'Lane A：blocked'],
                    nextAction={'description': 'global\n\nLane A: next'},
                    previousState={'nextAction': {'description': 'Lane X: obsolete'}})
        output = handoff.brief(data, 'A')
        self.assertIn('#/acceptedIssue 第 2 段 Lane A当前事项', output)
        self.assertIn('#/activeWork/3（另见下标 4） Lane A: 长', output)
        self.assertIn('…', output)
        self.assertLess(len(output), 600)
        self.assertIn('#/blockers/1 Lane A：blocked', output)
        self.assertIn('#/nextAction/description 第 2 段 Lane A: next', output)
        for word in ('wrong', 'other', 'old', 'mentions', 'waits', 'global', 'obsolete'):
            self.assertNotIn(word, output)
        with self.assertRaisesRegex(SystemExit, 'unknown lane'):
            handoff.brief(data, 'X')

    def test_archived_paragraphs_inside_array_items_keep_source_indices(self):
        data = dict(lastUpdated='then', acceptedIssue='', nextAction={'description': 'global'},
                    activeWork=['Lane D: first\r\n\r\n [历史D] old work\r\n\r\ncontinued'],
                    blockers=['Lane B: other', 'Lane D: blocked\n\n[历史D停点快照] Lane D: old blocker',
                              'Lane D: another'])
        output = handoff.brief(data, 'D')
        self.assertIn('#/activeWork/0 Lane D: first continued', output)
        self.assertIn('#/blockers/1（另见下标 2） Lane D: blocked', output)
        self.assertNotIn('old', output)
        self.assertIn('old blocker', data['blockers'][1])

    def test_real_cli_is_read_only_and_rejects_bad_arguments(self):
        def run(*args):
            return subprocess.run([sys.executable, '-B', 'scripts/handoff.py', *args],
                                  cwd=handoff.ROOT, text=True, capture_output=True)

        target = handoff.ROOT / 'HANDOFF.md'
        before = target.read_bytes()
        overview = run('brief')
        self.assertEqual(overview.returncode, 0)
        self.assertIn('C5', overview.stdout)
        self.assertNotIn('工具页线', overview.stdout)
        result = run('brief', '--lane', 'C5')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('C5 工具页线', result.stdout)
        self.assertIn('未列此线专属下一步', result.stdout)
        self.assertNotIn('Lane C:', result.stdout)
        self.assertEqual(run().returncode, 2)
        for args in [('brief', '--lane', 'unknown'), ('brief', '--lane'), ('check', '--lane', 'A')]:
            result = run(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr)
            self.assertEqual(result.stdout, '')
        self.assertEqual(target.read_bytes(), before)

    def test_integrity_checks_in_an_isolated_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / 'scripts/handoff.py'
            script.parent.mkdir()
            script.write_bytes((handoff.ROOT / 'scripts/handoff.py').read_bytes())
            source = root / 'docs/handoff.json'
            source.parent.mkdir()
            data = json.loads((handoff.ROOT / 'docs/handoff.json').read_text(encoding='utf-8'))
            data['readingOrder'] = data['mandatoryReadingOrder'] = ['HANDOFF.md']
            target = root / 'HANDOFF.md'
            target.write_text('stale', encoding='utf-8')
            source.write_text(json.dumps(data), encoding='utf-8')

            def check(*args):
                return subprocess.run([sys.executable, '-B', str(script), *args],
                                      cwd=root, text=True, capture_output=True)

            self.assertIn('HANDOFF.md is stale', check('check').stderr)
            self.assertIn('unknown lane', check('brief', '--lane', 'unknown').stderr)
            target.write_text(handoff.render(data), encoding='utf-8')
            self.assertEqual(check('check').returncode, 0)
            data['readingOrder'] = []
            source.write_text(json.dumps(data), encoding='utf-8')
            self.assertIn('reading orders differ', check('brief').stderr)
            self.assertIn('reading orders differ', check('check').stderr)
            data['readingOrder'] = data['mandatoryReadingOrder'] = ['missing.md']
            source.write_text(json.dumps(data), encoding='utf-8')
            self.assertIn('missing mandatory reading', check('brief', '--lane', 'A').stderr)
            self.assertIn('missing mandatory reading', check('check').stderr)
