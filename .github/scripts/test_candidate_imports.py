"""Offline pilot replay, from the repo root with the historical objects locally available.

    python3 -I -B .github/scripts/test_candidate_imports.py
    python3 -I -B .github/scripts/test_candidate_imports.py --history

The second command needs full history; missing commits fail instead of fetching.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import candidate_imports as pilot  # noqa: E402

SCRIPT = Path(pilot.__file__)
PROVIDER = 'cj_message.lio_plan_memory'
COMMAND = 'backend/cj_api/lio_memory_command_run.py'
READER = '09525bfd2aa7251ffa3a2ea8d6142187c3df4c7f'  # #3116
REMOVAL = '617ba976329714db394ae6cc37544ec058833889'  # #3147


class IsolatedTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.root, env=self.env, text=True).strip()

    def commit(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                 'commit', '-qm', 'sample')
        return self.git('rev-parse', 'HEAD')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(PATH='/usr/bin:/bin', HOME=tmp.name, GIT_CONFIG_NOSYSTEM='1')
        self.git('init', '-q', '--template=')
        for path in [pilot.STATUS_TEST, pilot.LIST_TEST, 'backend/agent/tests/test_worker_memory_commands.py',
                     *pilot.PG.values()]:
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).touch()
        (self.root / pilot.STATUS_TEST).write_text('from cj_api.lio_memory_command_run import read\n')
        self.provider = pilot.MODULES[PROVIDER]
        self.commit(self.provider, 'def old(): pass\n')
        self.base = self.commit(COMMAND, 'def read():\n    from cj_message.lio_plan_memory import old as saved\n')

    def check(self, head, code):
        before = self.git('status', '--porcelain'), self.git('show-ref'), self.git('count-objects')
        result = subprocess.run([sys.executable, '-I', '-B', SCRIPT, self.base, head], cwd=self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        self.assertEqual(before, (self.git('status', '--porcelain'), self.git('show-ref'), self.git('count-objects')))
        report = json.loads(result.stdout)
        self.assertFalse(report['merge_allowed'])
        self.assertEqual(report['validation'], 'FULL_REQUIRED')
        return report

    def test_nested_alias_and_no_import_or_working_tree_reads(self):
        marker = self.root / 'executed'
        head = self.commit(self.provider, f'open({str(marker)!r}, "w")\ndef replacement(): pass\n')
        (self.root / self.provider).write_text('def old(): pass\n')
        report = self.check(head, 1)
        self.assertEqual(report['missing'], [dict(module=PROVIDER, symbol='old', path=COMMAND, line=2)])
        self.assertFalse(marker.exists())

    def test_invalid_input_and_unknown_scope(self):
        for arg in ['HEAD', self.base[:9], self.git('rev-parse', 'HEAD^{tree}'), '0' * 40]:
            self.check(arg, 2)
        self.check(self.commit('other.py', 'pass\n'), 2)

    def test_unknown_consumers_and_deletion_are_not_clean(self):
        for source in ['from cj_message.lio_plan_memory import *', 'importlib.import_module(name)',
                       'from cj_message import lio_plan_memory as pm\ngetattr(pm, name)', 'def broken(']:
            with self.subTest(source=source):
                self.check(self.commit(pilot.LIST_TEST, source), 2)
        (self.root / pilot.LIST_TEST).unlink()
        self.check(self.commit(pilot.STATUS_TEST, 'from cj_api.lio_memory_command_run import read as r\n'), 2)

    def test_ambiguous_and_conditional_providers_stop(self):
        self.check(self.commit(self.provider, 'if flag:\n    def old(): pass\n'), 2)
        self.check(self.commit('backend/other/cj_message/lio_plan_memory.py', 'def old(): pass\n'), 2)

    def test_conflicting_changes_stop(self):
        head = self.commit(self.provider, 'def first(): pass\n')
        self.git('checkout', '-q', '--detach', self.base)
        self.base = self.commit(self.provider, 'def second(): pass\n')
        self.assertEqual(self.check(head, 2)['error'], 'merge conflict')

    def test_relative_and_module_alias(self):
        path = 'backend/message/cj_message/peer.py'
        src = 'from .lio_plan_memory import old as x\nfrom . import lio_plan_memory as pm\npm.new()'
        self.assertEqual(list(pilot.references(path, src)),
                         [(PROVIDER, 'old', 1), (PROVIDER, None, 2), (PROVIDER, 'new', 3)])


# Exact recorded bases, then actual pre-merge main, and #3180's repair.
class HistoricalTests(unittest.TestCase):
    def test_original_branches_and_repair(self):
        for base, head, tree in [
            ('fecb22f936e29bad5f450adf48a30d80ad29e5a1', READER, '3e8d122fc546ffccbb886782ec6fd9c40310d12d'),
            ('bed834832a47b9bd14283894bc81f6bddce67964', REMOVAL, '7a550296e1cc8e15c54bd43a820236d152d3d454'),
            ('cf30d0f671396e68ca7a37cbdf96702dde9ae66a', '1cbeb4c8546bbf93f05e0950613fca31e6a56cb4',
             '6b6ab909abbeab14e995b0110cac58350bfd360a'),
        ]:
            with self.subTest(head=head):
                report, code = pilot.replay(base, head)
                self.assertEqual(code, 0, report)
                self.assertEqual(report['tree'], tree)
                self.assertFalse(report['merge_allowed'])
                self.assertEqual(report['missing'], [])

    def test_combination_in_both_orders_and_actual_merge(self):
        for base, head, tree in [
            (READER, REMOVAL, '30544086941038ec0e5fee2edb5d3d09cba0afa2'),
            (REMOVAL, READER, '30544086941038ec0e5fee2edb5d3d09cba0afa2'),
            ('bba12406f28e7838f58d12f1a80e0b5d8df6037b', REMOVAL, 'fb7ffa4fd38d9621309de4882f525fa1bf9e9488'),
        ]:
            with self.subTest(base=base):
                report, code = pilot.replay(base, head)
                self.assertEqual(code, 1, report)
                self.assertEqual(report['tree'], tree)
                self.assertIn('_listed', report['removed'][PROVIDER])
                self.assertEqual(report['missing'], [dict(module=PROVIDER, symbol='_listed', path=COMMAND, line=164)])
                self.assertIn(COMMAND, report['consumers'][PROVIDER])
                self.assertIn(pilot.LIST_TEST, report['tests'])
                self.assertEqual(set(report['pg_groups']), {'lio_projection', 'lio_memory_consent'})


if __name__ == '__main__':
    if '--history' in sys.argv:
        sys.argv.remove('--history')
        unittest.main()
    else:
        unittest.main(defaultTest='IsolatedTests')
