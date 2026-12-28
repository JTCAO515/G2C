"""Single entry for all non-PostgreSQL checks (ADR-0004). PostgreSQL suites: scripts/pg_suites.py.

Usage: uv run --locked python -B scripts/test.py
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'

# Domain pytest suites that need no database (feasibility/needs/trip run in pg_suites.py).
DOMAINS = ('agent', 'auth', 'cleanup', 'draft', 'fact', 'feedback', 'manual_edit', 'memory_jobs',
           'memory_withdrawal', 'message', 'place', 'run', 'service_request', 'storage', 'trace', 'usage')
# cj_api wire checks that need a PostgreSQL config run in pg_suites.py.
PG_WIRE_CHECKS = {'feasibility_wire_checks.py', 'needs_cohost_checks.py',
                  'memory_management_wire_checks.py', 'memory_cohost_checks.py'}
# Standalone check scripts (no database), run as `python <script>` from their tests directory.
STANDALONE = ('fact/tests/check_examples.py', 'fact/tests/independent_overflow_checks.py',
              'fact/tests/independent_time_checks.py', 'message/tests/auth_consumption.py',
              'message/tests/context_query_tests.py', 'place/tests/https_transport_checks.py',
              'place/tests/secret_body_controls.py', 'place/tests/secret_echo_checks.py',
              'place/tests/trip_projection_checks.py', 'run/tests/display_projected_checks.py',
              'run/tests/display_snapshot_checks.py', 'run/tests/original_usage_read_checks.py',
              'run/tests/usage_boundary_probe.py', 'run/tests/usage_composition_checks.py',
              'usage/tests/protected_status_checks.py', 'memory/tests/binding_checks.py',
              'memory/tests/typed_unit.py')
# Modules without a __main__ runner.
STANDALONE_MODULES = (('message/tests', 'history_context_tests'),)
CONTRACT_SCRIPTS = ('scripts/check_contract.py', 'contracts/auth/check.py', 'contracts/auth/check_email.py',
                    'contracts/auth/check_ui.py', 'contracts/message/check.py',
                    'contracts/message/check_list_cursor.py', 'contracts/message/check_message_cursor.py',
                    'contracts/message/check_send_permit.py',
                    'contracts/ui/check_contract.py')


def env():
    value = {k: v for k, v in os.environ.items() if not k.startswith(('PG', 'LIBPQ'))}
    value.update(CJ_ENV='local', PYTHONDONTWRITEBYTECODE='1')
    return value


def run(label, argv, cwd=ROOT, extra_path=None, executable=sys.executable):
    print(f'::group::{label}', flush=True)
    current = env()
    if extra_path:
        current['PYTHONPATH'] = str(extra_path)
    code = subprocess.run([executable, *argv], cwd=cwd, env=current).returncode
    print('::endgroup::', flush=True)
    return label, code


def main():
    pytest = ['-m', 'pytest', '-q', '-p', 'no:cacheprovider']
    results = [run('default entry failure propagation',
                   ['-B', '-m', 'unittest', '-v', 'scripts.test_test_entry'])]
    results.append(run('backend/tests', [*pytest, 'backend/tests']))
    results.append(run('jt', [*pytest, 'jt']))
    results.append(run('deploy boundaries', [*pytest, 'deploy/tests'],
                       extra_path=os.pathsep.join((str(ROOT),str(ROOT/'scripts')))))
    results.append(run('Supabase M4 boundaries', [*pytest, 'scripts/test_supabase_m4.py'],extra_path=ROOT/'scripts'))
    tests = BACKEND / 'cj_api/tests'
    results.append(run('cj_api unit', ['-B', '-m', 'unittest', 'discover', '-s', '.', '-p', 'test_*.py'], tests, tests))
    for check in sorted(p.name for p in tests.glob('*_checks.py') if p.name not in PG_WIRE_CHECKS):
        results.append(run(f'cj_api {check}', ['-B', '-m', 'unittest', 'discover', '-s', '.', '-p', check], tests, tests))
    for domain in DOMAINS:
        results.append(run(f'backend/{domain}', [*pytest, 'tests'], BACKEND / domain))
    for script in STANDALONE:
        path = BACKEND / script
        results.append(run(f'backend/{script}', ['-B', path.name], path.parent, path.parent))
    for directory, module in STANDALONE_MODULES:
        results.append(run(f'backend/{directory}/{module}', ['-B', '-m', 'unittest', module],
                           BACKEND / directory, BACKEND / directory))
    results.append(run('evaluation/cj028', [*pytest, 'tests'], ROOT / 'evaluation/cj028', ROOT / 'evaluation/cj028'))
    results.append(run('eval/optimization', ['-B', '-m', 'unittest', '-v', 'eval.optimization.test_score']))
    results.append(run('eval/lio_simulated_user',
                       ['-B', '-m', 'unittest', 'discover', '-s', 'eval/lio_simulated_user/tests', '-v']))
    results.append(run('eval/multiturn', ['-B', '-m', 'unittest', '-v', 'eval.multiturn.tests.test_multiturn']))
    results.append(run('eval/lio_calendar_transitions',
                       [*pytest, 'eval/tests/test_lio_calendar_transitions.py']))
    results.append(run('eval/lio_voice', [*pytest, 'eval/tests/test_lio_voice.py']))
    results.append(run('eval/callsites', [*pytest, 'eval/tests/test_callsites.py']))
    results.append(run('eval/lio_answer_quality', [*pytest, 'eval/tests/test_lio_answer_quality.py']))
    results.append(run('eval/lio_rich_eval', [*pytest, 'eval/tests/test_lio_rich_eval.py']))
    results.append(run('eval/lio_fact_evidence_report', [*pytest, 'eval/tests/test_lio_fact_evidence_report.py']))
    results.append(run('eval/eval_budget', [*pytest, 'eval/tests/test_eval_budget.py']))
    results.append(run('eval/live_amap_entries', [*pytest, 'eval/tests/test_live_amap_entries.py']))
    results.append(run('eval/lio_entry_judge', [*pytest, 'eval/tests/test_lio_entry_judge.py']))
    results.append(run('eval/release_eval', [*pytest, 'eval/tests/test_release_eval.py']))
    results.append(run('eval/basic_chain', [*pytest, 'eval/tests/test_basic_chain.py','eval/tests/test_basic_cost_v2.py',
                       'eval/tests/test_basic_native_v2.py','eval/tests/test_basic_joint_v2.py','eval/tests/test_basic_driver_v2.py',
                       'eval/tests/test_basic_chain_sm06_prefixes.py']))
    results.append(run('tooling/datasets',
                       ['-B', '-m', 'unittest', 'discover', '-s', 'tooling/datasets',
                        '-t', '.', '-p', 'test_*.py', '-v']))
    # GEPA uses its accepted project lock and environment, not the production root dependencies.
    results.append(run('tooling/optimization',
                       ['run', '--project', 'tooling/optimization', '--locked', 'python',
                        '-B', '-m', 'unittest', '-v', 'tooling.optimization.test_optimization'],
                       extra_path=ROOT, executable='uv'))
    results.append(run('tooling/training preflight',
                       ['-B', '-m', 'unittest', 'discover', '-s', 'tooling/training',
                        '-p', 'test_*.py', '-v']))
    results.append(run('tooling/training F schema', ['-B', 'tooling/training/check_f_dataset.py', '-v']))
    results.append(run('tooling/release flags and script', ['-B', '-m', 'unittest', '-v', 'tooling.release.test_release']))
    results.append(run('tooling/redesign assets',
                       ['run', '--project', 'tooling/redesign', '--locked', 'python',
                        '-B', '-m', 'unittest', '-v', 'tooling.redesign.test_assets'], executable='uv'))
    results.append(run('ops/recovery-preflight', [*pytest, '.'], ROOT / 'ops/recovery-preflight'))
    results.append(run('fact expiry checks', ['-B', '-m', 'unittest', '-v', 'scripts.test_fact_expiry']))
    # #1757: annotates facts due within 14 days (warning) or expired (error); exits 0 on any date.
    results.append(run('fact expiry alarm', ['-B', 'scripts/fact_expiry.py']))
    # #2740: the unified fact cards due for review (two levels); a list to work from, exits 0 on any date.
    results.append(run('fact card review list checks', ['-B', '-m', 'unittest', '-v', 'scripts.test_fact_cards_due']))
    results.append(run('fact card review list', ['-B', 'scripts/fact_cards_due.py']))
    # #2740: the NIA list reader, offline only; the live read runs once a day in .github/workflows/nia-watch.yml.
    results.append(run('nia watch checks', ['-B', '-m', 'unittest', '-v', 'scripts.test_nia_watch']))
    results.append(run('web/vercel ignoreCommand', ['-B', '-m', 'unittest', '-v', 'scripts.test_web_vercel_ignore']))
    # The website's offline checks (#1862): every scripts/test_*.cjs under node's built-in test runner.
    node_tests = sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / 'scripts').glob('test_*.cjs'))
    if shutil.which('node') is None:
        print('web node tests: node not found', flush=True)
        results.append(('web node tests', 1))
    else:
        results.append(run('web node tests', ['--test', *node_tests], executable='node'))
    results.append(run('contracts/api proposal', ['-B', '-m', 'unittest', 'contracts/api/check_trip_content_v2_schema_proposal.py']))
    results.append(run('contracts/trip structured3', ['-B', 'contracts/trip/check_structured_v3.py']))
    results.append(run('contracts/trip structured4', ['-B', 'contracts/trip/check_structured_v4.py']))
    results.append(run('contracts/message calendar2', ['-B', 'contracts/message/check_trip_v2.py']))
    for script in CONTRACT_SCRIPTS:
        results.append(run(script, ['-B', script]))
    results.append(run('i18n high-risk parity gate',
                       ['-B', 'scripts/check_i18n_high_risk_parity.py', '--strict']))
    results.append(run('8-lang parity gate tests',
                       ['-B', '-m', 'unittest', '-v', 'scripts.test_check_8lang_parity']))
    results.append(run('8-lang parity gate',
                       ['-B', 'scripts/check_8lang_parity.py']))
    results.append(run('openapi', ['-m', 'openapi_spec_validator', 'contracts/api/openapi.json']))
    failed = [label for label, code in results if code]
    print(f'{len(results) - len(failed)}/{len(results)} passed' + (f'; FAILED: {", ".join(failed)}' if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
