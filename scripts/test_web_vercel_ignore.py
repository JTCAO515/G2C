"""Offline checks for Vercel Git cutover configs (#1719, #3572, #3573) and rollback script.

Verifies that web/vercel.json, lab/vercel.json, and vercel-beta-admin/vercel.json all disable
Vercel's Git auto-deployment (`git.deploymentEnabled == false`), that deprecated `ignoreCommand`
entries are removed from web/ and lab/, and that web/vercel.json still pins `regions == ["hkg1"]`.
Also keeps unit checks for lab/scripts/ignore-build.sh (retained for rollback).

Usage: python3 -B -m unittest -v scripts.test_web_vercel_ignore
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VERCEL_CONFIGS = (
    'web/vercel.json',
    'lab/vercel.json',
    'vercel-beta-admin/vercel.json',
)


def load_json(rel_path):
    return json.loads((ROOT / rel_path).read_text(encoding='utf-8'))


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

    def ignore(self, command, env='production', previous='', commit='', cwd='web'):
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


class VercelGitCutoverTests(unittest.TestCase):
    def test_all_projects_disable_git_deployments_and_drop_ignore_command(self):
        for rel_path in VERCEL_CONFIGS:
            with self.subTest(config=rel_path):
                config = load_json(rel_path)
                self.assertIsInstance(config, dict)
                git_cfg = config.get('git')
                self.assertIsInstance(git_cfg, dict, f'{rel_path} missing git config object')
                self.assertIs(git_cfg.get('deploymentEnabled'), False)
                self.assertNotIn('ignoreCommand', config)

    def test_functions_run_in_hong_kong(self):
        """Form data must not pass through Vercel's default US region (compliance, 2026-11-26)."""
        config = load_json('web/vercel.json')
        self.assertEqual(config['regions'], ['hkg1'])
        self.assertNotIn('functions', config)  # no per-function override can move one back out

    def test_web_and_lab_retain_runtime_settings(self):
        web = load_json('web/vercel.json')
        self.assertEqual(web['framework'], 'astro')
        self.assertEqual(web['installCommand'], 'npm ci')
        self.assertEqual(web['buildCommand'], 'npm run build')
        self.assertEqual(web['outputDirectory'], 'dist')
        self.assertIs(web['cleanUrls'], True)
        self.assertIs(web['trailingSlash'], False)
        self.assertTrue(web['headers'])
        self.assertTrue(web['rewrites'])

        lab = load_json('lab/vercel.json')
        self.assertEqual(lab['framework'], 'nextjs')
        self.assertEqual(
            [c['path'] for c in lab['crons']],
            ['/api/tick', '/api/harness/run'],
        )
        self.assertTrue(lab['headers'])


class LabIgnoreBuildScriptTests(unittest.TestCase):
    """Retained rollback script checks (no longer wired by lab/vercel.json)."""

    COMMAND = f"sh {ROOT / 'lab/scripts/ignore-build.sh'}"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))
        self.repo.commit('lab/app/page.tsx', 'v1')

    def tearDown(self):
        self.tmp.cleanup()

    def run_lab(self, env='production', previous='', commit=''):
        return self.repo.ignore(self.COMMAND, env=env, previous=previous, commit=commit, cwd='lab')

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
            self.assertEqual(shallow.ignore(self.COMMAND, env='production', cwd='lab'), 1)
            self.assertEqual(shallow.ignore(self.COMMAND, env='preview', cwd='lab'), 0)


if __name__ == '__main__':
    unittest.main()
