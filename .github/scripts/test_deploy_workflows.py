"""Offline validation tests for deploy-web.yml and deploy-lab.yml (Phase 2, Refs #3573).

Usage: uv run --locked python -B .github/scripts/test_deploy_workflows.py
"""
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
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

    def _run_deploy_step(self, job: dict, stdout_text: str = '', stderr_text: str = '', exit_code: int = 0):
        deploy_step = next(s for s in job['steps'] if s.get('id') == 'deploy')
        run_script = deploy_step['run']
        self.assertIn('set -euo pipefail', run_script)
        self.assertIn('2>&1 | tee "$deploy_log"', run_script)
        self.assertIn('trap \'rm -f "$deploy_log"\' EXIT', run_script)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bin_dir = tmp_path / 'bin'
            bin_dir.mkdir()
            stdout_file = tmp_path / 'stdout.txt'
            stderr_file = tmp_path / 'stderr.txt'
            stdout_file.write_text(stdout_text, encoding='utf-8')
            stderr_file.write_text(stderr_text, encoding='utf-8')
            gh_output = tmp_path / 'github_output.txt'
            gh_summary = tmp_path / 'github_summary.txt'
            gh_output.write_text('', encoding='utf-8')
            gh_summary.write_text('', encoding='utf-8')

            stub = bin_dir / 'vercel'
            stub.write_text(
                '#!/usr/bin/env bash\n'
                f'cat "{stdout_file}"\n'
                f'cat "{stderr_file}" >&2\n'
                f'exit {exit_code}\n',
                encoding='utf-8',
            )
            stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

            env = {
                **os.environ,
                'PATH': f'{bin_dir}:{os.environ.get("PATH", "/usr/bin:/bin")}',
                'GITHUB_OUTPUT': str(gh_output),
                'GITHUB_STEP_SUMMARY': str(gh_summary),
                'GITHUB_SHA': '0123456789abcdef0123456789abcdef01234567',
            }
            proc = subprocess.run(
                ['bash', '-e', '-c', run_script],
                env=env,
                capture_output=True,
                text=True,
            )
            return proc, gh_output.read_text(encoding='utf-8'), gh_summary.read_text(encoding='utf-8')

    def test_deploy_url_parsing_regressions_vercel_68_9_0(self):
        web_prod = self.web['jobs']['deploy-production']
        web_prev = self.web['jobs']['deploy-preview']
        lab_prod = self.lab['jobs']['deploy-production']

        # Real output captured from deploy-web run 51252696607 (on stderr with ANSI erase sequences).
        web_preview_stderr = (
            'Retrieving project…\n'
            'Deploying jtcao515s-projects/go2china\n'
            'Inspect         https://vercel.com/jtcao515s-projects/go2china/7TfAvsHgJnw8rQ4AJ8obhwxFpm5g\n'
            'Preview         https://go2china-rlmt42gow-jtcao515s-projects.vercel.app\n'
            'Building…\n'
            'Downloaded 322 deployment files: 842.000ms\n'
            '\x1b[2K\x1b[1A\x1b[2K\x1b[GPreview         https://go2china-rlmt42gow-jtcao515s-projects.vercel.app\n'
            'Completing…\n'
        )
        # Real output captured from deploy-lab run 51252708097 (with ▲ Aliased custom domain).
        lab_prod_stderr = (
            'Retrieving project…\n'
            'Deploying jtcao515s-projects/lio-lab\n'
            'Inspect         https://vercel.com/jtcao515s-projects/lio-lab/5pUkS8mG5c3VTmwRuoJfu7ErzRVC\n'
            'Production      https://lio-hfm7v2gnx-jtcao515s-projects.vercel.app\n'
            'Building…\n'
            'Using prebuilt build artifacts from .vercel/output\n'
            '\x1b[2K\x1b[1A\x1b[2K\x1b[GProduction      https://lio-hfm7v2gnx-jtcao515s-projects.vercel.app\n'
            'Completing…\n'
            '▲ Aliased         https://lab.cjtech.space\n'
        )

        cases = [
            (
                'web-preview-real-stderr-ansi',
                web_prev,
                '',
                web_preview_stderr,
                0,
                'https://go2china-rlmt42gow-jtcao515s-projects.vercel.app',
            ),
            (
                'web-prod-real-stderr-ansi',
                web_prod,
                '',
                lab_prod_stderr.replace('lio-lab', 'go2china').replace('lio-hfm7v2gnx', 'go2china-prod123'),
                0,
                'https://go2china-prod123-jtcao515s-projects.vercel.app',
            ),
            (
                'lab-prod-real-stderr-ansi-aliased',
                lab_prod,
                '',
                lab_prod_stderr,
                0,
                'https://lio-hfm7v2gnx-jtcao515s-projects.vercel.app',
            ),
            (
                'labeled-last-match-wins',
                web_prev,
                '',
                (
                    'Preview         https://go2china-old.vercel.app\n'
                    '\x1b[2K\x1b[GPreview         https://go2china-final.vercel.app\n'
                    'Completing…\n'
                ),
                0,
                'https://go2china-final.vercel.app',
            ),
            (
                'labeled-beats-bare-fallback',
                lab_prod,
                'https://bare-older.vercel.app\n',
                'Production      https://labeled-final.vercel.app\n▲ Aliased         https://lab.cjtech.space\n',
                0,
                'https://labeled-final.vercel.app',
            ),
            (
                'bare-stdout-fallback',
                web_prod,
                'https://go2china-bare123.vercel.app\n',
                'Inspect         https://vercel.com/jtcao515s-projects/go2china/abc\n',
                0,
                'https://go2china-bare123.vercel.app',
            ),
            (
                'carriage-return-and-sgr-osc-ansi',
                web_prev,
                '',
                (
                    'Uploading...\r'
                    '\x1b[32mPreview\x1b[0m         '
                    '\x1b]8;;https://go2china-osc.vercel.app\x07https://go2china-osc.vercel.app\x1b]8;;\x07\n'
                ),
                0,
                'https://go2china-osc.vercel.app',
            ),
            (
                'inspect-and-aliased-only-fails',
                lab_prod,
                '',
                (
                    'Inspect         https://vercel.com/jtcao515s-projects/lio-lab/abc\n'
                    'Completing…\n'
                    '▲ Aliased         https://lab.cjtech.space\n'
                ),
                0,
                None,
            ),
            (
                'non-vercel-domain-or-path-rejected',
                web_prod,
                'https://evil.example.com\n',
                'Production      https://go2china-bad.vercel.app/unexpected/path\n',
                0,
                None,
            ),
            (
                'vercel-exit-code-preserved-by-pipefail',
                web_prev,
                '',
                'Preview         https://go2china-failed.vercel.app\nError: deploy aborted\n',
                1,
                None,
            ),
        ]

        for name, job, out_text, err_text, code, expected_url in cases:
            with self.subTest(case=name):
                proc, gh_output, gh_summary = self._run_deploy_step(
                    job, stdout_text=out_text, stderr_text=err_text, exit_code=code,
                )
                if expected_url is not None:
                    self.assertEqual(proc.returncode, 0, msg=f'{proc.stdout}\n{proc.stderr}')
                    self.assertEqual(gh_output.strip(), f'url={expected_url}')
                    self.assertIn(expected_url, gh_summary)
                else:
                    self.assertNotEqual(proc.returncode, 0, msg=f'expected failure for {name}')
                    self.assertEqual(gh_output.strip(), '')
                    if code == 0:
                        self.assertIn('::error::Unexpected Vercel deploy output', proc.stdout)


if __name__ == '__main__':
    unittest.main()
