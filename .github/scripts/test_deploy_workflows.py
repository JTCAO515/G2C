"""Offline validation tests for deploy-web.yml and deploy-lab.yml (Phase 2, Refs #3573).

Usage: uv run --locked python -B .github/scripts/test_deploy_workflows.py
"""
from pathlib import Path
import re
import unittest

try:
    import yaml
except ModuleNotFoundError as exc:
    raise SystemExit(
        'PyYAML is required; run with `uv run --locked python -B .github/scripts/test_deploy_workflows.py`.'
    ) from exc

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / '.github' / 'workflows'
WEB_WF = WORKFLOWS / 'deploy-web.yml'
LAB_WF = WORKFLOWS / 'deploy-lab.yml'

EXPECTED_ORG_ID = 'team_vLT8SL2mQJJSnXbD9GzVLP4K'
EXPECTED_WEB_PROJECT_ID = 'prj_FrwJTY713VvcDKvk6J7QrBgpsbn2'
EXPECTED_LAB_PROJECT_ID = 'prj_otUqWHKC94n4yNeMdfSx0hegXQe9'
EXPECTED_CLI_SPEC = 'vercel@68.9.0'
EXPECTED_NODE_VERSION = '26'
EXPECTED_WEB_REGION = 'hkg1'

SECRET_PATTERNS = (
    re.compile(r'vcp_[A-Za-z0-9]{16,}'),
    re.compile(r'vck_[A-Za-z0-9]{16,}'),
    re.compile(r'vercel_[A-Za-z0-9]{16,}'),
    re.compile(r'ghp_[A-Za-z0-9]{20,}'),
    re.compile(r'github_pat_[A-Za-z0-9_]{20,}'),
    re.compile(r'sk-[A-Za-z0-9_-]{20,}'),
    re.compile('/' + 'Users/'),
)


def load_workflow(path: Path):
    text = path.read_text(encoding='utf-8')
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise AssertionError(f'{path.name} did not parse to a YAML mapping')
    return text, data


def triggers(data: dict) -> dict:
    # PyYAML 1.1 parses unquoted `on:` as boolean True.
    return data.get('on', data.get(True, {}))


class DeployWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.web_text, cls.web = load_workflow(WEB_WF)
        cls.lab_text, cls.lab = load_workflow(LAB_WF)

    def test_no_hardcoded_secrets_or_local_paths(self):
        for name, text in (('deploy-web.yml', self.web_text), ('deploy-lab.yml', self.lab_text)):
            for pattern in SECRET_PATTERNS:
                with self.subTest(workflow=name, pattern=pattern.pattern):
                    self.assertIsNone(pattern.search(text))

    def test_top_level_permissions_empty_and_timeouts_bounded(self):
        for name, data in (('deploy-web.yml', self.web), ('deploy-lab.yml', self.lab)):
            with self.subTest(workflow=name):
                self.assertEqual(data.get('permissions'), {})
                for job_id, job in data['jobs'].items():
                    timeout = job.get('timeout-minutes')
                    self.assertIsInstance(timeout, int, f'{name}:{job_id} missing integer timeout-minutes')
                    self.assertGreater(timeout, 0)
                    self.assertLessEqual(timeout, 30)

    def test_web_triggers_and_paths(self):
        on = triggers(self.web)
        expected_paths = [
            'web/**',
            'backend/fact/cj_fact/**',
            'knowledge/visitor/entries/**',
            'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json',
            '.github/workflows/deploy-web.yml',
        ]
        self.assertEqual(on['push']['branches'], ['main'])
        self.assertEqual(on['push']['paths'], expected_paths)
        self.assertEqual(on['pull_request']['branches'], ['main'])
        self.assertEqual(on['pull_request']['paths'], expected_paths)
        env_input = on['workflow_dispatch']['inputs']['environment']
        self.assertEqual(env_input['type'], 'choice')
        self.assertEqual(env_input['options'], ['preview', 'production'])

    def test_lab_triggers_and_paths(self):
        on = triggers(self.lab)
        self.assertEqual(on['push']['branches'], ['main'])
        self.assertEqual(on['push']['paths'], ['lab/**', '.github/workflows/deploy-lab.yml'])
        self.assertNotIn('pull_request', on)
        self.assertIn('workflow_dispatch', on)

    def test_vercel_ids_and_variable_overrides(self):
        web_env = self.web['env']
        self.assertEqual(
            web_env['VERCEL_ORG_ID'],
            f"${{{{ vars.VERCEL_ORG_ID || '{EXPECTED_ORG_ID}' }}}}",
        )
        self.assertEqual(
            web_env['VERCEL_PROJECT_ID'],
            f"${{{{ vars.VERCEL_WEB_PROJECT_ID || '{EXPECTED_WEB_PROJECT_ID}' }}}}",
        )

        lab_env = self.lab['env']
        self.assertEqual(
            lab_env['VERCEL_ORG_ID'],
            f"${{{{ vars.VERCEL_ORG_ID || '{EXPECTED_ORG_ID}' }}}}",
        )
        self.assertEqual(
            lab_env['VERCEL_PROJECT_ID'],
            f"${{{{ vars.VERCEL_LAB_PROJECT_ID || '{EXPECTED_LAB_PROJECT_ID}' }}}}",
        )

    def test_fork_pr_guard_and_minimal_job_permissions(self):
        prod = self.web['jobs']['deploy-production']
        preview = self.web['jobs']['deploy-preview']
        lab_prod = self.lab['jobs']['deploy-production']

        self.assertIn('github.event.pull_request.head.repo.full_name == github.repository', preview['if'])
        self.assertEqual(preview['permissions'], {'contents': 'read', 'pull-requests': 'write'})
        self.assertEqual(prod['permissions'], {'contents': 'read'})
        self.assertEqual(lab_prod['permissions'], {'contents': 'read'})

        # Main production deploys must be guarded to refs/heads/main.
        self.assertIn("refs/heads/main", prod['if'])
        self.assertTrue(any('Require main branch' in s.get('name', '') for s in prod['steps']))
        self.assertTrue(any('Require main branch' in s.get('name', '') for s in lab_prod['steps']))

    def test_concurrency_policies(self):
        web_prod_conc = self.web['jobs']['deploy-production']['concurrency']
        self.assertIs(web_prod_conc['cancel-in-progress'], False)
        self.assertEqual(web_prod_conc['group'], 'deploy-web-production')

        web_prev_conc = self.web['jobs']['deploy-preview']['concurrency']
        self.assertIs(web_prev_conc['cancel-in-progress'], True)
        self.assertIn('github.ref', web_prev_conc['group'])

        lab_conc = self.lab['concurrency']
        self.assertIs(lab_conc['cancel-in-progress'], False)
        self.assertEqual(lab_conc['group'], 'deploy-lab-production')

    def test_missing_token_guard_and_no_token_exposure(self):
        jobs = [
            ('deploy-web.yml:deploy-production', self.web, self.web['jobs']['deploy-production']),
            ('deploy-web.yml:deploy-preview', self.web, self.web['jobs']['deploy-preview']),
            ('deploy-lab.yml:deploy-production', self.lab, self.lab['jobs']['deploy-production']),
        ]
        for label, wf, job in jobs:
            with self.subTest(job=label):
                self.assertNotIn('VERCEL_TOKEN', wf.get('env', {}))
                self.assertNotIn('VERCEL_TOKEN', job.get('env', {}))
                steps = job['steps']
                token_step = next(s for s in steps if s.get('id') == 'token')
                self.assertEqual(token_step['env'].get('VERCEL_TOKEN_SET'), "${{ secrets.VERCEL_TOKEN != '' }}")
                self.assertIn('has_token=false', token_step['run'])
                self.assertIn('has_token=true', token_step['run'])

                token_idx = steps.index(token_step)
                for step in steps[token_idx + 1:]:
                    self.assertIn("steps.token.outputs.has_token == 'true'", step.get('if', ''))
                    run_cmd = step.get('run', '')
                    self.assertNotIn('--token', run_cmd)
                    self.assertNotIn('secrets.VERCEL_TOKEN', run_cmd)
                    # Build scripts must not receive VERCEL_TOKEN.
                    if 'vercel build' in run_cmd:
                        self.assertNotIn('VERCEL_TOKEN', step.get('env', {}))
                    # Only pull and deploy steps receive VERCEL_TOKEN via env.
                    if 'VERCEL_TOKEN' in step.get('env', {}):
                        self.assertTrue(
                            'vercel pull' in run_cmd or 'vercel deploy' in run_cmd,
                            f'{label} exposes VERCEL_TOKEN to unexpected step {step.get("name")}',
                        )

    def test_pinned_cli_and_repo_root_prebuilt_sequence(self):
        cases = [
            (
                'deploy-web.yml:deploy-production',
                self.web['jobs']['deploy-production'],
                [
                    'vercel pull --yes --non-interactive --environment=production',
                    'vercel build --prod --yes --non-interactive',
                    f'vercel deploy --prebuilt --prod --regions {EXPECTED_WEB_REGION} --yes --non-interactive',
                ],
                True,
                EXPECTED_WEB_REGION,
            ),
            (
                'deploy-web.yml:deploy-preview',
                self.web['jobs']['deploy-preview'],
                [
                    'vercel pull --yes --non-interactive --environment=preview --git-branch="$GIT_BRANCH"',
                    'vercel build --yes --non-interactive',
                    f'vercel deploy --prebuilt --regions {EXPECTED_WEB_REGION} --yes --non-interactive',
                ],
                False,
                EXPECTED_WEB_REGION,
            ),
            (
                'deploy-lab.yml:deploy-production',
                self.lab['jobs']['deploy-production'],
                [
                    'vercel pull --yes --non-interactive --environment=production',
                    'vercel build --prod --yes --non-interactive',
                    'vercel deploy --prebuilt --prod --yes --non-interactive',
                ],
                True,
                None,
            ),
        ]
        for label, job, expected_cmds, expect_prod, expected_region in cases:
            with self.subTest(job=label):
                self.assertNotIn('defaults', job)
                install_steps = [s for s in job['steps'] if 'npm install' in s.get('run', '')]
                self.assertEqual(len(install_steps), 1)
                self.assertIn(EXPECTED_CLI_SPEC, install_steps[0]['run'])
                self.assertNotIn('@latest', install_steps[0]['run'])

                vc_steps = [
                    s for s in job['steps']
                    if any(tok in s.get('run', '') for tok in ('vercel pull', 'vercel build', 'vercel deploy'))
                ]
                self.assertEqual(len(vc_steps), 3)
                for step, expected in zip(vc_steps, expected_cmds):
                    self.assertNotIn('working-directory', step)
                    run_cmd = step['run']
                    self.assertIn(expected, run_cmd)
                    self.assertNotIn('--cwd', run_cmd)
                    self.assertNotRegex(run_cmd, r'(?m)^\s*cd\s+(web|lab)\b')
                    if 'vercel deploy' in run_cmd:
                        self.assertIn('--prebuilt', run_cmd)
                        if expect_prod:
                            self.assertIn('--prod', run_cmd)
                        else:
                            self.assertNotIn('--prod', run_cmd)
                        if expected_region is not None:
                            self.assertEqual(run_cmd.count('--regions'), 1)
                            self.assertRegex(
                                run_cmd,
                                rf'(?:^|\s)--regions\s+{re.escape(expected_region)}(?:\s|$)',
                            )

    def test_web_deploy_pins_hkg1_region(self):
        for job_id in ('deploy-production', 'deploy-preview'):
            with self.subTest(job=job_id):
                deploy_steps = [
                    s for s in self.web['jobs'][job_id]['steps']
                    if 'vercel deploy' in s.get('run', '')
                ]
                self.assertEqual(len(deploy_steps), 1)
                run_cmd = deploy_steps[0]['run']
                self.assertEqual(run_cmd.count('--regions'), 1)
                self.assertRegex(run_cmd, rf'(?:^|\s)--regions\s+{EXPECTED_WEB_REGION}(?:\s|$)')

    def test_node_version_aligned_with_vercel(self):
        jobs = [
            ('deploy-web.yml:deploy-production', self.web['jobs']['deploy-production']),
            ('deploy-web.yml:deploy-preview', self.web['jobs']['deploy-preview']),
            ('deploy-lab.yml:deploy-production', self.lab['jobs']['deploy-production']),
        ]
        for label, job in jobs:
            with self.subTest(job=label):
                setup_steps = [
                    s for s in job['steps']
                    if s.get('uses', '').startswith('actions/setup-node@')
                ]
                self.assertEqual(len(setup_steps), 1)
                self.assertEqual(str(setup_steps[0]['with']['node-version']), EXPECTED_NODE_VERSION)

    def test_web_fact_sync_check_and_idempotent_pr_comment(self):
        for job_id in ('deploy-production', 'deploy-preview'):
            runs = [s.get('run', '') for s in self.web['jobs'][job_id]['steps']]
            self.assertTrue(any('node web/scripts/sync-facts.mjs --check' in r for r in runs))

        comment_steps = [
            s for s in self.web['jobs']['deploy-preview']['steps']
            if s.get('uses') == 'actions/github-script@v7'
        ]
        self.assertEqual(len(comment_steps), 1)
        comment = comment_steps[0]
        self.assertIn("github.event_name == 'pull_request'", comment['if'])
        self.assertNotIn('VERCEL_TOKEN', comment.get('env', {}))
        script = comment['with']['script']
        self.assertNotIn('${{', script)
        self.assertIn('listComments', script)
        self.assertIn('updateComment', script)
        self.assertIn('createComment', script)
        self.assertIn('<!-- vercel-prebuilt-preview:go2china -->', script)


if __name__ == '__main__':
    unittest.main()
