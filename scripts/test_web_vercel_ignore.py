"""Offline checks for web/vercel.json ignoreCommand (#1719, #3572) and lab/scripts/ignore-build.sh.

Vercel runs ignoreCommand in the Root Directory (web/ or lab/) after cloning: exit 0 skips the build,
any other exit builds. Each case runs the command with sh in a throwaway repo.

Usage: python3 -B -m unittest -v scripts.test_web_vercel_ignore
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMAND = json.loads((ROOT / 'web/vercel.json').read_text(encoding='utf-8'))['ignoreCommand']


class Repo:
    def __init__(self, path):
        self.path = path
        self.git('init', '-q', '-b', 'main')
        self.commit('web/index.html', 'v1')

    def git(self, *args):
        env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid',
               'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.invalid'}
        return subprocess.run(['git', *args], cwd=self.path, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, name, text):
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', name)
        return self.git('rev-parse', 'HEAD')

    def merge(self, branch_files):
        """A pull request branch merged into main with a merge commit, like the GitHub merge button."""
        self.git('checkout', '-q', '-b', 'pr')
        for name, text in branch_files:
            self.commit(name, text)
        self.git('checkout', '-q', 'main')
        self.git('merge', '-q', '--no-ff', '-m', 'merge pr', 'pr')
        self.git('branch', '-q', '-D', 'pr')
        return self.git('rev-parse', 'HEAD')

    def ignore(self, env='production', previous='', commit='', cwd='web', command=COMMAND):
        current = {k: v for k, v in os.environ.items() if not k.startswith('VERCEL_')}
        current.update(VERCEL_ENV=env, VERCEL_GIT_PREVIOUS_SHA=previous)
        if commit:
            current['VERCEL_GIT_COMMIT_SHA'] = commit
        return subprocess.run(['sh', '-c', command], cwd=self.path / cwd, env=current,
                              capture_output=True).returncode

    def shallow_clone(self, target, depth):
        subprocess.run(['git', 'clone', '-q', f'--depth={depth}', f'file://{self.path}', str(target)],
                       check=True, capture_output=True, text=True)
        return Repo.from_existing(target)

    @classmethod
    def from_existing(cls, path):
        repo = cls.__new__(cls)
        repo.path = path
        return repo


class IgnoreCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def assertSkips(self, **kwargs):
        self.assertEqual(self.repo.ignore(**kwargs), 0)

    def assertBuilds(self, **kwargs):
        self.assertNotEqual(self.repo.ignore(**kwargs), 0)

    def test_functions_run_in_hong_kong(self):
        """Form data must not pass through Vercel's default US region (compliance, 2026-11-26)."""
        config = json.loads((ROOT / 'web/vercel.json').read_text(encoding='utf-8'))
        self.assertEqual(config['regions'], ['hkg1'])
        self.assertNotIn('functions', config)  # no per-function override can move one back out

    def test_fits_vercel_length_limit(self):
        self.assertLessEqual(len(COMMAND), 256)

    def test_merge_without_web_change_skips_production(self):
        self.repo.merge([('backend/app.py', 'x'), ('ios/App.swift', 'y')])
        self.assertSkips()

    def test_merge_with_web_change_deploys_production(self):
        self.repo.merge([('backend/app.py', 'x'), ('web/styles.css', 'y')])
        self.assertBuilds()

    def test_web_change_in_earlier_pr_commit_deploys(self):
        self.repo.merge([('web/app.js', 'x'), ('backend/app.py', 'y')])
        self.assertBuilds()

    def test_web_change_since_previous_deployment_deploys(self):
        previous = self.repo.git('rev-parse', 'HEAD')
        self.repo.merge([('web/app.js', 'x')])
        self.repo.merge([('backend/app.py', 'y')])
        self.assertBuilds(previous=previous)

    def test_no_web_change_since_previous_deployment_skips(self):
        self.repo.merge([('web/app.js', 'x')])
        previous = self.repo.git('rev-parse', 'HEAD')
        self.repo.merge([('backend/app.py', 'y')])
        self.repo.merge([('docs/a.md', 'z')])
        self.assertSkips(previous=previous)

    def test_previous_deployment_outside_shallow_clone_falls_back_to_merge_parent(self):
        self.repo.merge([('backend/app.py', 'y')])
        self.assertSkips(previous='0' * 40)
        self.repo.merge([('web/app.js', 'x')])
        self.assertBuilds(previous='0' * 40)

    def test_first_preview_without_web_change_skips(self):
        self.repo.commit('backend/app.py', 'x')
        self.assertSkips(env='preview')

    def test_first_preview_with_web_change_builds(self):
        self.repo.commit('web/app.js', 'x')
        self.assertBuilds(env='preview')

    def test_shallow_clone_without_head_parent_builds(self):
        self.repo.commit('backend/app.py', 'x')
        with tempfile.TemporaryDirectory() as clone_dir:
            shallow = self.repo.shallow_clone(Path(clone_dir), depth=1)
            self.assertEqual(shallow.ignore(env='preview'), 1)
            self.assertEqual(shallow.ignore(env='production', previous='0' * 40), 1)

    def test_shallow_clone_depth_two_checks_head_parent(self):
        self.repo.commit('backend/app.py', 'x')
        with tempfile.TemporaryDirectory() as clone_dir:
            shallow = self.repo.shallow_clone(Path(clone_dir), depth=2)
            self.assertEqual(shallow.ignore(env='preview'), 0)
            self.assertEqual(shallow.ignore(env='production', previous='0' * 40), 0)
        self.repo.commit('web/app.js', 'y')
        with tempfile.TemporaryDirectory() as clone_dir:
            shallow = self.repo.shallow_clone(Path(clone_dir), depth=2)
            self.assertEqual(shallow.ignore(env='preview'), 1)
            self.assertEqual(shallow.ignore(env='production', previous='0' * 40), 1)

    def test_preview_without_web_change_since_its_last_deployment_skips(self):
        previous = self.repo.commit('web/app.js', 'x')
        self.repo.commit('backend/app.py', 'y')
        self.assertSkips(env='preview', previous=previous)

    def test_single_commit_history_builds(self):
        self.assertEqual(self.repo.ignore(), 1)
        self.assertEqual(self.repo.ignore(env='preview'), 1)

    def test_redeploying_the_same_commit_builds(self):
        """A redeploy of the deployed commit (to pick up changed environment variables) must build: the previous
        deployment's SHA is HEAD, so the diff is empty and would skip it (dpl_37HsHonVsWUrRxvZVAYECDHc6p1C)."""
        self.repo.merge([('backend/app.py', 'x')])
        head = self.repo.git('rev-parse', 'HEAD')
        self.assertBuilds(previous=head)
        self.assertBuilds(env='preview', previous=head)
        previous = head
        self.repo.merge([('docs/a.md', 'y')])
        self.assertSkips(previous=previous)  # a later commit without web/ changes still skips


class LabIgnoreBuildScriptTests(unittest.TestCase):
    COMMAND = f"sh {ROOT / 'lab/scripts/ignore-build.sh'}"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))
        self.repo.commit('lab/app/page.tsx', 'v1')

    def tearDown(self):
        self.tmp.cleanup()

    def run_lab(self, env='production', previous='', commit=''):
        return self.repo.ignore(env=env, previous=previous, commit=commit, cwd='lab', command=self.COMMAND)

    def test_preview_always_skips(self):
        self.assertEqual(self.run_lab(env='preview'), 0)
        head = self.repo.commit('lab/app/page.tsx', 'v2')
        self.assertEqual(self.run_lab(env='preview', previous=head, commit=head), 0)
        self.assertEqual(self.run_lab(env='preview', previous='0' * 40), 0)

    def test_production_checks_previous_or_head_parent(self):
        previous = self.repo.git('rev-parse', 'HEAD')
        self.repo.commit('backend/app.py', 'x')
        self.assertEqual(self.run_lab(env='production', previous=previous), 0)
        self.assertEqual(self.run_lab(env='production'), 0)
        self.assertEqual(self.run_lab(env='production', previous='0' * 40), 0)

        head = self.repo.commit('lab/app/page.tsx', 'v2')
        self.assertEqual(self.run_lab(env='production'), 1)
        self.assertEqual(self.run_lab(env='production', previous=previous), 1)
        self.repo.commit('docs/note.md', 'z')
        self.assertEqual(self.run_lab(env='production', previous=previous), 1)
        self.assertEqual(self.run_lab(env='production', previous=head), 0)

    def test_production_same_commit_redeploy_and_shallow_clone_build(self):
        head = self.repo.commit('backend/app.py', 'x')
        self.assertEqual(self.run_lab(env='production', previous=head, commit=head), 1)
        self.assertEqual(self.run_lab(env='production', previous=head), 1)
        with tempfile.TemporaryDirectory() as clone_dir:
            shallow = self.repo.shallow_clone(Path(clone_dir), depth=1)
            self.assertEqual(shallow.ignore(env='production', cwd='lab', command=self.COMMAND), 1)
            self.assertEqual(shallow.ignore(env='preview', cwd='lab', command=self.COMMAND), 0)


if __name__ == '__main__':
    unittest.main()
