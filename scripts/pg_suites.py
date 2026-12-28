"""Run PostgreSQL-backed suites against new private Unix-socket clusters (ADR-0004).

Each group gets a fresh cluster under .local/pg-suites/<group> (git-ignored), applies
working-tree SQL only, runs its suite, then stops the cluster. No TCP listener, no
ambient DSN, no existing instance. Replaces the pin-era per-feature harnesses.

Usage: uv run --no-sync python -B scripts/pg_suites.py [GROUP ... | --shard I/N]
PostgreSQL binaries: CJ_PG_BINDIR, else `pg_config --bindir`.
"""
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / '.local/pg-suites'
BACKEND = ROOT / 'backend'


def bindir():
    explicit = os.environ.get('CJ_PG_BINDIR')
    if explicit:
        return Path(explicit)
    return Path(subprocess.check_output(['pg_config', '--bindir'], text=True).strip())


def clean_env():
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('PG', 'LIBPQ')) and k not in ('DATABASE_URL', 'CJ_DATABASE_URL')}
    env.update(LANG='C', LC_ALL='C', CJ_ENV='local', PYTHONDONTWRITEBYTECODE='1')
    return env


def pythonpath(*extra):
    domains = sorted(str(p) for p in BACKEND.iterdir() if p.is_dir())
    return os.pathsep.join([*map(str, extra), str(BACKEND), *domains])


@contextlib.contextmanager
def cluster(name, *, port, role, socket=None, pg=None, restart=None, root=None):
    root = Path(root) if root else WORK / name
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    socket = Path(socket) if socket else root / 's'
    if socket.exists():
        shutil.rmtree(socket)
    socket.mkdir(parents=True, mode=0o700)
    if len(str(socket / f'.s.PGSQL.{port}').encode()) >= 104:
        raise SystemExit(f'socket path too long for {name}; use a shorter checkout path')
    passfile = root / 'empty.pgpass'
    passfile.touch(mode=0o600)
    data, pg, env = root / 'data', pg or bindir(), clean_env()
    def run(*argv):
        subprocess.run([str(pg / argv[0]), *map(str, argv[1:])], env=env, check=True,
                       stdout=subprocess.DEVNULL)
    run('initdb', '-D', data, f'--username={role}', '--auth-local=trust', '--auth-host=reject',
        '--encoding=UTF8', '--locale=C')
    options = f"-c listen_addresses='' -k {socket} -p {port} -c unix_socket_permissions=0700"
    run('pg_ctl', '-D', data, '-l', root / 'postgres.log', '-o', options, '-w', 'start')
    if restart is not None:
        restart.append(lambda: (run('pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop'),
                                run('pg_ctl', '-D', data, '-l', root / 'postgres.log', '-o', options, '-w', 'start')))
    config = dict(host=str(socket), port=port, user=role, dbname='postgres', passfile=str(passfile),
                  connect_timeout=5, options='-c statement_timeout=10000 -c lock_timeout=5000 -c search_path=public')
    try:
        yield config
    finally:
        run('pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop')


def apply_sql(config, *paths, dbname=None):
    import psycopg
    with psycopg.connect(**dict(config, dbname=dbname or config['dbname'])) as c:
        for path in paths:
            c.execute((ROOT / path).read_text())


def script(path, *args, env=None):
    path = ROOT / path
    env = dict(env or clean_env(), PYTHONPATH=pythonpath(path.parent))
    return subprocess.run([sys.executable, '-B', path.name, *map(str, args)], cwd=path.parent, env=env).returncode


def site_packages():
    import psycopg
    return Path(psycopg.__file__).resolve().parents[1]


def fresh(*paths):
    for path in paths:
        path = BACKEND / path
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.exists():
            shutil.rmtree(path)


def pytest(path, env):
    return subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests'],
                          cwd=ROOT / path, env=env).returncode


def unittest_class(module_class, env):
    return subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', module_class],
                          cwd=BACKEND / 'cj_api/tests', env=env).returncode


def group_trip():
    with cluster('trip', port=55435, role='cj015_private') as config:
        import psycopg
        with psycopg.connect(**config, autocommit=True) as c:
            c.execute("CREATE DATABASE cj015_test ENCODING 'UTF8' TEMPLATE template0")
        apply_sql(config, 'backend/trip/sql/candidate.sql', 'backend/trip/tests/autosave_candidate.sql', dbname='cj015_test')
        nopass = BACKEND / 'trip/private-pg/no-password-file'
        nopass.parent.mkdir(exist_ok=True)
        nopass.touch(mode=0o600)
        env = dict(clean_env(), TRIP_TEST_SOCKET=config['host'],
                   PYTHONPATH=pythonpath(BACKEND / 'trip'))
        return pytest('backend/trip', env)


def _config_group(name, port, role, env_name, sql, checks):
    with cluster(name, port=port, role=role) as config:
        apply_sql(config, *sql)
        path = WORK / name / 'test-config.json'
        path.write_text(json.dumps(config))
        env = dict(clean_env(), **{env_name: str(path)},
                   PYTHONPATH=pythonpath(BACKEND / 'cj_api/tests'))
        return max(unittest_class(check, env) for check in checks)


def group_feasibility():
    return _config_group('feas', 55461, 'cj005feas', 'CJ005_FEASIBILITY_PG_CONFIG',
                         ['backend/needs/sql/candidate.sql'],
                         ['feasibility_wire_checks.FeasibilityChecks', 'needs_cohost_checks.NeedsCohostChecks'])


def group_memory_management():
    return _config_group('mm', 55462, 'cj005mm', 'CJ005_MANAGEMENT_PG_CONFIG',
                         ['backend/memory/schema.sql', 'backend/memory_management/schema.sql'],
                         ['memory_management_wire_checks.ManagementWireChecks', 'memory_cohost_checks.CohostChecks'])


def group_memory():
    # Fixed sockets/roles are part of these check modules; each gets its own cluster.
    fresh('memory/.local')
    local = BACKEND / 'memory/.local'
    local.mkdir()
    (local / 'empty.pgpass').touch(mode=0o600)
    status = 0
    with cluster('memory', port=56111, role='cj011_owner', socket='/tmp/cj011-memory-01a16218'):
        env = dict(clean_env(), PYTHONPATH=pythonpath(BACKEND / 'memory/tests'))
        status |= script('backend/memory/tests/pg_checks.py', '--setup', env=env)
    # additional_checks.py only re-runs pg_checks test_10/test_11, already covered above.
    for name, port in (('guard', 56112), ('list', 56113), ('manual', 56114), ('cancel', 56115)):
        (local / name).mkdir()  # each check module creates its own passfile
        module = {'cancel': 'cancellation_receipt_checks'}.get(name, name + '_checks')
        with cluster('memory-' + name, port=port, role='cj011_' + name,
                     socket=f'/tmp/cj011-{name}-01a16218'):
            status |= script(f'backend/memory/tests/{module}.py')
    status |= script('backend/memory/tests/consume_current_checks.py')
    status |= script('backend/memory/tests/lifecycle_seam_checks.py')
    return status


def group_domain_runners():
    # Self-provisioning private-cluster runners owned by each domain.
    pg, driver = bindir(), site_packages()
    fresh('cleanup/.local', 'feedback/.local', 'memory_management/.local')
    status = 0
    status |= script('backend/cleanup/tests/private_pg.py', '--pg-bin', pg, '--driver', driver)
    status |= script('backend/cleanup/tests/private_close_pg.py', '--pg-bin', pg, '--driver', driver)
    status |= script('backend/cleanup/tests/private_progress_pg.py', '--pg-bin', pg, '--driver', driver,
                     '--auth-root', BACKEND / 'auth')
    status |= script('backend/feedback/tests/private_pg.py', '--pg-bin', pg)
    env = dict(clean_env(), CJ_PG16_BINDIR=str(pg), CJ_PG17_BINDIR=str(pg))
    status |= script('backend/memory_management/tests/run_private_pg.py', env=env)
    status |= script('backend/memory_management/tests/run_guarded_pg.py', env=env)
    status |= script('backend/usage/tests/pg_probe.py', env=env)
    status |= script('backend/usage/tests/pg_read_probe.py', env=env)
    return status


def group_run():
    # RUN checks connect as the OS user on the default port and expect PostgreSQL 16.
    import getpass
    pg16 = Path(os.environ.get('CJ_PG16_BINDIR', bindir()))
    fresh('run/.local')
    status = 0
    for socket, checks, after_restart in (
            ('run/.local/socket', 'pg_checks.py', 'pg_restart_read.py'),
            ('run/.local/binding/socket', 'pg_binding_checks.py', 'pg_binding_restart.py')):
        restart = []
        with cluster('run-' + checks[:-3], port=5432, role=getpass.getuser(), socket=BACKEND / socket,
                     pg=pg16, restart=restart):
            status |= script(f'backend/run/tests/{checks}')
            restart[0]()  # real server restart before the recovery read
            status |= script(f'backend/run/tests/{after_restart}')
    return status


def group_message():
    # MESSAGE checks pin their data directory under backend/message/.local-pg-0N.
    status = 0
    for private, port, checks in (('.local-pg-01', 55439, 'check_postgres.py'),
                                  ('.local-pg-02', 55440, 'check_history_postgres.py')):
        restart = []
        with cluster('message-' + private, port=port, role='cj009', root=BACKEND / 'message' / private,
                     restart=restart):
            status |= script(f'backend/message/tests/{checks}', 'setup')
            status |= script(f'backend/message/tests/{checks}')
            if checks == 'check_history_postgres.py':
                status |= subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', 'history_gate_tests'],
                                         cwd=BACKEND / 'message/tests', env=clean_env()).returncode
            restart[0]()
            status |= script(f'backend/message/tests/{checks}', 'restart-check')
    return status


def group_migrations():
    return subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/migrate.py'), 'verify'], env=clean_env()).returncode


def group_feasibility_domain():
    # test_current_read provisions its own private cluster from CJ_PG17_BINDIR.
    return pytest('backend/feasibility', dict(clean_env(), CJ_PG17_BINDIR=str(bindir())))


def group_e2e():
    # P2a end to end: fresh cluster, migrations 1-10, local app, worker, SSE (FakeProvider).
    sys.path.insert(0, str(ROOT / 'scripts'))
    import migrate
    import psycopg
    with cluster('e2e', port=55480, role='cj_e2e') as config:
        with psycopg.connect(**config, autocommit=True) as conn:
            migrate.up(conn, migrate.load(), migrate.load()[-1]['version'])
        path = WORK / 'e2e' / 'conninfo.json'
        path.write_text(json.dumps(config))
        env = dict(clean_env(), CJ_E2E_CONNINFO=str(path))
        return subprocess.run([sys.executable, '-B', 'e2e_local.py'], cwd=BACKEND / 'agent/tests', env=env).returncode


def group_needs():
    # conftest provisions its own private cluster from CJ_PG17_BINDIR.
    fresh('needs/.local')
    return pytest('backend/needs', dict(clean_env(), CJ_PG17_BINDIR=str(bindir())))


def group_local_context_schema():
    # #170: real private PG permissions and revision-fence protocol, not host activation.
    return script('backend/cj_api/tests/local_context_schema_pg.py')


def group_local_needs_fence():
    # #170 module L1: canonical admission + runtime PG; formal host activates in PR4.
    return script('backend/cj_api/tests/local_needs_fence_pg.py')


def group_local_budget_exit():
    # #170 local quota module L1; formal host activates in PR4.
    return script('backend/cj_api/tests/local_budget_exit_pg.py')


def group_local_protection_schema():
    # #170 durable local protection schema/upgrade, not host activation.
    return script('backend/cj_api/tests/local_protection_schema_pg.py')


def group_local_run_host():
    # #170 formal local factory, operator CLI and worker on real runtime PG.
    return script('backend/cj_api/tests/local_run_host_pg.py')


def group_registered_usage_schema():
    # #242 schema/RLS/old-consumer contract checks; business execution stays UNRUN.
    return script('backend/cj_api/tests/registered_usage_schema_pg.py')


def group_registered_exit():
    # Formal @2 legacy behavior plus smaller code-owned tool reservations.
    results=[script('backend/cj_api/tests/'+name)for name in
             ('registered_exit_pg.py','bounded_tool_reservation_pg.py')]
    return 1 if any(results)else 0


def group_memory_run():
    # #227: actual signed API/worker on the restricted runtime role, never --real.
    sys.path.insert(0, str(ROOT / 'scripts'))
    import migrate
    import psycopg
    with cluster('memory_run', port=55489, role='cj227_private',
                 socket=f'/tmp/cj227-runtime-{os.getpid()}') as config:
        with psycopg.connect(**config, autocommit=True) as conn:
            migrate.up(conn, migrate.load(), migrate.load()[-1]['version'])
        path = WORK / 'memory_run/conninfo.json'
        path.write_text(json.dumps(config))
        return script('backend/memory/tests/runtime_host_pg.py',
                      env=dict(clean_env(), CJ_E2E_CONNINFO=str(path),
                               PYTHONPATH=pythonpath(BACKEND / 'agent/tests', ROOT / 'scripts')))


def group_travel_context():
    return script('backend/cj_api/tests/travel_context_pg.py')


def group_travel_message():
    status=script('backend/cj_api/tests/travel_message_pg.py')
    status|=script('backend/run/tests/probe_formal_memory.py')
    return status


def group_place_tool():
    return script('backend/cj_api/tests/place_tool_pg.py')


def _fresh_runtime_check(name, port, role, socket, check):
    # Shared test setup only; every check gets its own restricted fresh PG.
    sys.path.insert(0,str(ROOT/'scripts'))
    import migrate
    import psycopg
    with cluster(name,port=port,role=role,socket=socket) as config:
        with psycopg.connect(**config,autocommit=True) as conn:
            migrate.up(conn,migrate.load(),migrate.load()[-1]['version'])
        path=WORK/name/'conninfo.json';path.write_text(json.dumps(config))
        return script(check,env=dict(clean_env(),CJ_E2E_CONNINFO=str(path)))


def group_memory_typed():
    # #227: genuine B leases, signed typed API, runtime-role PG and actual worker/CLI.
    return _fresh_runtime_check('memory_typed',55496,'cj227_typed',
        f'/tmp/cj227-typed-{os.getpid()}','backend/memory/tests/typed_pg.py')


def group_trip_manual():
    # #285: canonical AUTH, restricted PG, sole Proposal/confirmation/act path.
    return _fresh_runtime_check('trip_manual',55487,'cj285_manual',
        f'/tmp/cj285-manual-{os.getpid()}','backend/trip/tests/manual_pg.py')


def group_fact_tool():
    return script('backend/cj_api/tests/fact_tool_pg.py')


def group_needs_runtime():
    return script('backend/cj_api/tests/needs_runtime_pg.py')


def group_feasibility_runtime():
    return _fresh_runtime_check('feasibility_runtime',55498,'cj281_runtime',
        f'/tmp/cj281-runtime-{os.getpid()}','backend/feasibility/tests/runtime_pg.py')


def group_needs_trip():
    return _fresh_runtime_check('needs_trip',55499,'cj204_source',
        f'/tmp/cj204-source-{os.getpid()}','backend/draft/tests/needs_runtime_pg.py')


def group_needs_actions():
    return _fresh_runtime_check('needs_actions',55500,'cj285_needs',
        f'/tmp/cj285-needs-{os.getpid()}','backend/trip/tests/needs_actions_pg.py')


def group_structured_read():
    return _fresh_runtime_check('structured_read',55501,'cj_structured_read',
        f'/tmp/cj-structured-read-{os.getpid()}','backend/trip/tests/structured_read_pg.py')


def group_trip_calendar():
    return _fresh_runtime_check('trip_calendar',55502,'cj861_calendar',
        f'/tmp/cj861-calendar-{os.getpid()}','backend/trip/tests/calendar_pg.py')


def group_edit_memory():
    return _fresh_runtime_check('edit_memory',55503,'cj344_memory',
        f'/tmp/cj344-memory-{os.getpid()}','backend/memory/tests/edit_runtime_pg.py')


def group_scoped_runtime():
    return _fresh_runtime_check('scoped_runtime',55504,'cj336_scope',
        f'/tmp/cj336-scope-{os.getpid()}','backend/manual_edit/tests/scoped_runtime_pg.py')


def group_scoped_result():
    return _fresh_runtime_check('scoped_result',55505,'cj360_result',
        f'/tmp/cj360-result-{os.getpid()}','backend/cj_api/tests/scoped_result_pg.py')


def group_place_draft_source():
    return script('backend/cj_api/tests/place_draft_source_pg.py')


def group_message_source():
    status=_fresh_runtime_check('message_source',55506,'cj403_source',
        f'/tmp/cj403-source-{os.getpid()}','backend/cj_api/tests/message_source_pg.py')
    status|=_fresh_runtime_check('erasure_headers',55861,'cj_erasure_headers',
        f'/tmp/cj-erasure-headers-{os.getpid()}','backend/cj_api/tests/erasure_headers_pg.py')
    status|=_fresh_runtime_check('erasure_headers_scoped',55862,'cj_headers_scoped',
        f'/tmp/cj-headers-scoped-{os.getpid()}','backend/cj_api/tests/erasure_headers_scoped_pg.py')
    return status


def group_cleanup_foundation():
    return _fresh_runtime_check('cleanup_foundation',55507,'cj402_cleanup',
        f'/tmp/cj402-cleanup-{os.getpid()}','backend/cleanup/tests/foundation_pg.py')


def group_feedback_runtime():
    return _fresh_runtime_check('feedback_runtime',55508,'cj15_feedback',
        f'/tmp/cj15-feedback-{os.getpid()}','backend/cj_api/tests/feedback_runtime_pg.py')


def group_memory_history():
    return _fresh_runtime_check('memory_history',55508,'cj409_history',
        f'/tmp/cj409-history-{os.getpid()}','backend/memory_jobs/tests/queue_pg.py')


def group_memory_publication():
    # #410: signed candidate review and original publication on restricted PG.
    status=script('backend/memory_jobs/tests/publication_pg.py')
    status|=script('backend/memory_jobs/tests/current_result_pg.py')
    status|=script('backend/memory_jobs/tests/publication_tail_pg.py')
    status|=script('backend/memory_jobs/tests/ending_source_pg.py')
    status|=script('backend/memory_jobs/tests/producer_pg.py')
    return status


def group_account_gateway():
    return _fresh_runtime_check('account_gateway',55509,'cj27_account',
        f'/tmp/cj27-account-{os.getpid()}','backend/cj_api/tests/account_gateway_pg.py')


def group_account_retention():
    return _fresh_runtime_check('account_retention',55510,'cj27_retention',
        f'/tmp/cj27-retention-{os.getpid()}','backend/cj_api/tests/account_retention_pg.py')


def group_account_inflight():
    return _fresh_runtime_check('account_inflight',55511,'cj27_inflight',
        f'/tmp/cj27-inflight-{os.getpid()}','backend/cj_api/tests/account_inflight_pg.py')


GROUPS = {'e2e': group_e2e, 'migrations': group_migrations, 'feasibility_domain': group_feasibility_domain, 'message': group_message, 'run': group_run, 'needs': group_needs, 'trip': group_trip, 'feasibility': group_feasibility, 'memory_management': group_memory_management,
          'memory': group_memory, 'domain_runners': group_domain_runners,
          'local_context_schema': group_local_context_schema, 'local_needs_fence': group_local_needs_fence, 'local_budget_exit': group_local_budget_exit, 'local_protection_schema': group_local_protection_schema, 'local_run_host': group_local_run_host, 'registered_usage_schema': group_registered_usage_schema, 'registered_exit': group_registered_exit, 'memory_run': group_memory_run, 'travel_context': group_travel_context, 'travel_message': group_travel_message, 'place_tool': group_place_tool,'memory_typed': group_memory_typed,'trip_manual': group_trip_manual,'fact_tool': group_fact_tool,'needs_runtime': group_needs_runtime,'feasibility_runtime': group_feasibility_runtime,'needs_trip': group_needs_trip,'needs_actions': group_needs_actions,'structured_read': group_structured_read,'trip_calendar': group_trip_calendar,'edit_memory': group_edit_memory,'scoped_runtime': group_scoped_runtime,'scoped_result': group_scoped_result,'place_draft_source': group_place_draft_source,'message_source': group_message_source,'cleanup_foundation': group_cleanup_foundation,'feedback_runtime': group_feedback_runtime,'memory_history': group_memory_history,'account_gateway': group_account_gateway,'account_retention': group_account_retention,'account_inflight':group_account_inflight,'memory_publication':group_memory_publication}


def group_device_v2():
    return _fresh_runtime_check('device_v2',55513,'cj27_device_v2',
        f'/tmp/cj27-device-v2-{os.getpid()}','backend/cj_api/tests/device_v2_pg.py')


def group_source_travel():
    return _fresh_runtime_check('source_travel',55514,'cj403_source_travel',
        f'/tmp/cj403-source-travel-{os.getpid()}','backend/cj_api/tests/source_travel_pg.py')


GROUPS.update(device_v2=group_device_v2,source_travel=group_source_travel)


def group_device_v3():
    return _fresh_runtime_check('device_v3',55515,'cj27_device_v3',
        f'/tmp/cj27-device-v3-{os.getpid()}','backend/cj_api/tests/device_v3_pg.py')


GROUPS.update(device_v3=group_device_v3)



def group_background_jobs():
    return _fresh_runtime_check('background_jobs',55517,'cj_bg_55517',
        f'/tmp/cj-bg-55517-{os.getpid()}','backend/cj_api/tests/background_jobs_pg.py')


def group_background_inflight():
    return _fresh_runtime_check('background_inflight',55518,'cj_bg_55518',
        f'/tmp/cj-bg-55518-{os.getpid()}','backend/cj_api/tests/background_inflight_pg.py')


def group_background_current():
    return _fresh_runtime_check('background_current',55519,'cj_bg_55519',
        f'/tmp/cj-bg-55519-{os.getpid()}','backend/cj_api/tests/background_current_pg.py')


def group_background_limits():
    return _fresh_runtime_check('background_limits',55520,'cj_bg_55520',
        f'/tmp/cj-bg-55520-{os.getpid()}','backend/cj_api/tests/background_limits_pg.py')


GROUPS.update(background_jobs=group_background_jobs,background_inflight=group_background_inflight,background_current=group_background_current,background_limits=group_background_limits)


def group_memory_ending_worker():
    return _fresh_runtime_check('memory_ending_worker',55521,'cj_memory_ending',
        f'/tmp/cj-memory-ending-{os.getpid()}','backend/memory_jobs/tests/ending_background_pg.py')


def group_memory_incremental_worker():
    return _fresh_runtime_check('memory_incremental_worker',55522,'cj_memory_incremental',
        f'/tmp/cj-memory-incremental-{os.getpid()}','backend/memory_jobs/tests/producer_background_pg.py')


def group_memory_auto_ending():
    return _fresh_runtime_check('memory_auto_ending',55523,'cj_memory_auto_end',
        f'/tmp/cj-memory-auto-end-{os.getpid()}','backend/memory_jobs/tests/auto_ending_worker_pg.py')


GROUPS.update(memory_ending_worker=group_memory_ending_worker,memory_incremental_worker=group_memory_incremental_worker,
              memory_auto_ending=group_memory_auto_ending)


def group_memory_account_cleanup():
    status=script('backend/memory_withdrawal/tests/account_admission_pg.py')
    status|=script('backend/memory_withdrawal/tests/account_hooks_pg.py')
    return status


GROUPS.update(memory_account_cleanup=group_memory_account_cleanup)


def group_local_cleanup_host():
    return _fresh_runtime_check('local_cleanup_host',55804,'cj27_host_hooks',
        f'/tmp/cj-host-hooks-{os.getpid()}','backend/cj_api/tests/local_cleanup_host_pg.py')


GROUPS.update(local_cleanup_host=group_local_cleanup_host)


def group_memory_decision():
    return _fresh_runtime_check('memory_decision',55810,'cj_memory_decision',
        f'/tmp/cj-memory-decision-{os.getpid()}','backend/memory_jobs/tests/decision_jobs_pg.py')


GROUPS.update(memory_decision=group_memory_decision)


def group_lio_trip_save():
    # #2690: the Lio TripSavePort on real runtime PG (default scope: first travel turn creates the journey, nothing is
    # saved before the App accepts, replay and a malformed call create no journey). The script builds its own cluster.
    # `--host-scope` needs migration 0073 and runs in lio_trip_save_host.
    return script('backend/cj_api/tests/lio_trip_save_pg.py')


GROUPS.update(lio_trip_save=group_lio_trip_save)


def group_lio_trip_save_host():
    # #2644/#2690, migration 0073: the same TripSavePort run with a standard account's MESSAGE scope (it contains '/'),
    # then the migration itself: refused at 72, stored at 73, down refused while such a proposal exists.
    return (script('backend/cj_api/tests/lio_trip_save_pg.py', '--host-scope')
            or script('backend/cj_api/tests/lio_trip_scope_0073_pg.py'))


GROUPS.update(lio_trip_save_host=group_lio_trip_save_host)


def group_lio_trip_read():
    # #2644: the new chain's journey read (trip, trip facts, changes) on restricted PG with a standard account scope.
    return _fresh_runtime_check('lio_trip_read',55899,'cj2644_trip_read',
        f'/tmp/cj2644-read-{os.getpid()}','backend/cj_api/tests/lio_trip_read_pg.py')


GROUPS.update(lio_trip_read=group_lio_trip_read)


def group_lio_trip_edit():
    # #2644: edit_trip through TripSavePort on restricted PG with a standard account scope (needs migration 0073).
    return _fresh_runtime_check('lio_trip_edit',55899,'cj2644_trip_edit',
        f'/tmp/cj2644-edit-{os.getpid()}','backend/cj_api/tests/lio_trip_edit_pg.py')


GROUPS.update(lio_trip_edit=group_lio_trip_edit)


def group_lio_trip_wish_keep():
    # #2211, #2426: a place with no day becomes a confirmed wish; a re-plan does not drop what the traveler settled.
    return _fresh_runtime_check('lio_trip_wish_keep',55899,'cj2211_wish_keep',
        f'/tmp/cj2211-wish-{os.getpid()}','backend/cj_api/tests/lio_trip_wish_keep_pg.py')


GROUPS.update(lio_trip_wish_keep=group_lio_trip_wish_keep)


def group_lio_trip_writes():
    # #2690 boxes 3 and 4 with a standard account: lost reply, claims from status lines only, no identifier to the model.
    return _fresh_runtime_check('lio_trip_writes',55900,'cj2690_trip_writes',
        f'/tmp/cj2690-writes-{os.getpid()}','backend/cj_api/tests/lio_trip_writes_2690_pg.py')


GROUPS.update(lio_trip_writes=group_lio_trip_writes)


def group_trip_readback():
    # #1723 L1: a saved Beijing trip, edited through edit_trip, read back as the App's home, roadbook request and ride.
    return _fresh_runtime_check('trip_readback',55917,'cj1723_readback',
        f'/tmp/cj1723-readback-{os.getpid()}','backend/cj_api/tests/trip_readback_1723_pg.py')


GROUPS.update(trip_readback=group_trip_readback)


def group_background_v3():
    return script('backend/run/tests/probe_background_v3.py')


GROUPS.update(background_v3=group_background_v3)


def group_memory_item_erasure():
    return _fresh_runtime_check('memory_item_erasure',55816,'cj_memory_item_erasure',
        f'/tmp/cj-memory-item-erasure-{os.getpid()}','backend/memory_withdrawal/tests/erasure_freeze_pg.py')


def group_memory_shared_erasure():
    return _fresh_runtime_check('memory_shared_erasure',55817,'cj_memory_shared_erasure',
        f'/tmp/cj-memory-shared-erasure-{os.getpid()}','backend/memory_withdrawal/tests/shared_job_candidate_pg.py')


def group_memory_erasure_api():
    return _fresh_runtime_check('memory_erasure_api',55818,'cj_memory_erasure_api',
        f'/tmp/cj-memory-erasure-api-{os.getpid()}','backend/memory_withdrawal/tests/erasure_api_pg.py')


GROUPS.update(memory_item_erasure=group_memory_item_erasure,memory_shared_erasure=group_memory_shared_erasure,
              memory_erasure_api=group_memory_erasure_api)


def group_memory_fence_only():
    # #2622: unreadable stored Memory gives a fence-only RUN on real typed storage and the runtime role.
    return _fresh_runtime_check('memory_fence_only',55819,'cj_memory_fence_only',
        f'/tmp/cj-memory-fence-only-{os.getpid()}','backend/memory_withdrawal/tests/fence_only_run_pg.py')


GROUPS.update(memory_fence_only=group_memory_fence_only)


def group_memory_trip_erasure():
    return _fresh_runtime_check('memory_trip_erasure',55824,'cj_memory_trip_erasure',
        f'/tmp/cj-memory-trip-erasure-{os.getpid()}','backend/memory_withdrawal/tests/trip_item_erasure_pg.py')


def group_memory_decision_evidence():
    return _fresh_runtime_check('memory_decision_evidence',55826,'cj_memory_decision_evidence',
        f'/tmp/cj-memory-decision-evidence-{os.getpid()}','backend/memory_withdrawal/tests/decision_evidence_pg.py')


GROUPS.update(memory_trip_erasure=group_memory_trip_erasure,memory_decision_evidence=group_memory_decision_evidence)


def group_memory_erasure_driver():
    return _fresh_runtime_check('memory_erasure_driver',55827,'cj_memory_erasure_driver',
        f'/tmp/cj-memory-erasure-driver-{os.getpid()}','backend/memory_withdrawal/tests/erasure_driver_pg.py')


GROUPS.update(memory_erasure_driver=group_memory_erasure_driver)


def group_memory_payload():
    return script('backend/run/tests/probe_memory_payload.py')


GROUPS.update(memory_payload=group_memory_payload)


def group_device_completion():
    original = _fresh_runtime_check('device_completion',55827,'cj_device_completion',
        f'/tmp/cj-device-completion-{os.getpid()}','backend/cj_api/tests/device_completion_pg.py')
    provided = _fresh_runtime_check('device_v4',55870,'cj_device_v4',
        f'/tmp/cj-device-v4-{os.getpid()}','backend/cj_api/tests/device_v4_pg.py')
    return original or provided


GROUPS.update(device_completion=group_device_completion)


def group_deploy_recovery():
    return script('scripts/deploy_recovery_check.py')


GROUPS.update(deploy_recovery=group_deploy_recovery)


def group_supabase_namespace():
    return script('scripts/supabase_m4_pg_check.py')


GROUPS.update(supabase_namespace=group_supabase_namespace)


def group_real_services():
    return script('backend/cj_api/tests/real_services_pg.py')


GROUPS.update(real_services=group_real_services)


def group_supabase_pool_reset():
    return script('scripts/supabase_pool_local_check.py')


GROUPS.update(supabase_pool_reset=group_supabase_pool_reset)


def group_hk_demo_period_extension():
    return script('scripts/hk_demo_period_extension_check.py')


GROUPS.update(hk_demo_period_extension=group_hk_demo_period_extension)


def group_hk_recovery():
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    return script('scripts/hk_recovery_local_check.py',env=dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH']))


GROUPS.update(hk_recovery=group_hk_recovery)


def group_hk_backup_online():
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    return script('scripts/hk_backup_online_local_check.py',env=dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH']))


GROUPS.update(hk_backup_online=group_hk_backup_online)


def group_hk_cloud_rehearsal():
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    return script('scripts/hk_cloud_rehearsal_local_check.py',env=dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH']))


GROUPS.update(hk_cloud_rehearsal=group_hk_cloud_rehearsal)


def group_hk_delivery_notify():
    # #2239: CJ_MESSAGE_DELIVERY_NOTIFY sends an empty pg_notify at commit only; the idle worker's LISTEN wakes on it.
    return script('scripts/hk_delivery_notify_local_check.py')


GROUPS.update(hk_delivery_notify=group_hk_delivery_notify)


def group_hk_b110_scale():
    # B110-1 (#I06): PG17 LISTEN/NOTIFY reconnect + TurnDatabaseLease <=2 connections + cj_account roster safety.
    return script('scripts/hk_b110_scale_pg_check.py')


GROUPS.update(hk_b110_scale=group_hk_b110_scale)


def group_hk_typed_memory():
    return script('backend/cj_api/tests/hk_typed_memory_pg.py')


GROUPS.update(hk_typed_memory=group_hk_typed_memory)


def group_hk_typed_worker():
    return script('backend/cj_api/tests/hk_typed_worker_pg.py') or script('scripts/hk_demo_local_check.py')


GROUPS.update(hk_typed_worker=group_hk_typed_worker)


def group_lio_projection():
    return (script('backend/cj_api/tests/lio_projection_pg.py')
            or script('backend/cj_api/tests/hk_multiuser_pg.py')
            or script('backend/cj_api/tests/lio_ordinary_unsettled_pg.py')
            or script('backend/cj_api/tests/lio_harness_pg.py')
            # #2647: stored Memory on the new chain, with pause and a real item erasure.
            or script('backend/cj_api/tests/lio_harness_memory_pg.py')
            # #3317: a cut-off intake and an unreadable official page still get an answer.
            or script('backend/cj_api/tests/lio_no_answer_pg.py')
            or script('backend/cj_api/tests/lio_readonly_daily_activity_pg.py')
            or script('backend/cj_api/tests/lio_harness_state_pg.py')
            # #3019: pool accounts keep no Memory (CJ_SIGNIN_POOL_MEMORY_OFF), real worker and API.
            or script('backend/cj_api/tests/signin_pool_memory_pg.py'))


GROUPS.update(lio_projection=group_lio_projection)


def group_lio_timeline_status():
    return script('backend/cj_api/tests/lio_timeline_status_pg.py')


GROUPS.update(lio_timeline_status=group_lio_timeline_status)


def group_lio_place_check():
    return script('backend/cj_api/tests/lio_place_check_pg.py')


GROUPS.update(lio_place_check=group_lio_place_check)


def group_lio_origin_compat():
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    return script('backend/cj_api/tests/lio_origin_compat_pg.py',
                  env=dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH']))


GROUPS.update(lio_origin_compat=group_lio_origin_compat)


def group_lio_calendar():
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    return script('backend/cj_api/tests/local_lio_calendar_pg.py',
                  env=dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH']))


GROUPS.update(lio_calendar=group_lio_calendar)


def group_runtime_fixture_registry():
    return script('backend/cj_api/tests/runtime_fixture_registry_pg.py')


GROUPS.update(runtime_fixture_registry=group_runtime_fixture_registry)


def group_runtime_cancel():
    return script('backend/cj_api/tests/runtime_native_dialogue_pg.py')


GROUPS.update(runtime_cancel=group_runtime_cancel)


def group_runtime_fixture_observer():
    return script('backend/cj_api/tests/runtime_fixture_observer_pg.py')


GROUPS.update(runtime_fixture_observer=group_runtime_fixture_observer)


def group_runtime_release_witness():
    return script('backend/cj_api/tests/runtime_release_witness_pg.py')


GROUPS.update(runtime_release_witness=group_runtime_release_witness)


def group_runtime_fixture_boundary():
    return script('backend/cj_api/tests/runtime_fixture_boundary_pg.py')


GROUPS.update(runtime_fixture_boundary=group_runtime_fixture_boundary)


def _lio_exploration_env():
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    return dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH'])


# #2417: default generation v1 -> scoped v2 -> native4 undo/receipt/Card3 and a moved Trip
# head, on the base production factory fixture (its own private cluster per language).
def group_lio_pipeline_revision_undo():
    return script('backend/cj_api/tests/lio_pipeline_revision_undo_pg.py',env=_lio_exploration_env())


GROUPS.update(lio_pipeline_revision_undo=group_lio_pipeline_revision_undo)


def _lio_exploration_parts():
    # Read the literal PARTS tuple without importing the suite (it imports this module).
    import ast
    source=(BACKEND/'cj_api/tests/lio_exploration_origin_pg.py').read_text(encoding='utf-8')
    for node in ast.parse(source).body:
        if isinstance(node,ast.Assign) and [getattr(t,'id',None) for t in node.targets]==['PARTS']:
            parts=ast.literal_eval(node.value)
            if parts and all(isinstance(p,str) for p in parts) and len(set(parts))==len(parts):
                return parts
    raise SystemExit('lio_exploration_origin_pg.py must define a literal PARTS tuple of unique names')


def _lio_exploration_group(part):
    def group():
        return script('backend/cj_api/tests/lio_exploration_origin_pg.py',part,env=_lio_exploration_env())
    return group


def group_lio_exploration_flow():
    return script('backend/cj_api/tests/lio_exploration_flow_pg.py',env=_lio_exploration_env())


# One group per independent origin proof (formerly a single ~37 min group), then the flow script.
_LIO_EXPLORATION_PARTS=_lio_exploration_parts()
_LIO_EXPLORATION={'lio_exploration_'+part:_lio_exploration_group(part) for part in _LIO_EXPLORATION_PARTS}
_LIO_EXPLORATION.update(lio_exploration_flow=group_lio_exploration_flow)
if len(_LIO_EXPLORATION)!=len(_LIO_EXPLORATION_PARTS)+1 or set(_LIO_EXPLORATION)&set(GROUPS):
    raise SystemExit('lio exploration group names collide')
GROUPS.update(_LIO_EXPLORATION)


# #2422: plan-now on a saved Trip regenerates the plan (own items kept, others replaced),
# on the base production factory fixture (its own private cluster per language).
def group_lio_pipeline_replan():
    return script('backend/cj_api/tests/lio_pipeline_replan_pg.py',env=_lio_exploration_env())


GROUPS.update(lio_pipeline_replan=group_lio_pipeline_replan)


def group_trip_stop_replacement():
    # #1723 / #2136: the native4 saved-trip fixture starts its own private cluster.
    return script('backend/cj_api/tests/stop_replacement_pg.py', env=_lio_exploration_env())


GROUPS.update(trip_stop_replacement=group_trip_stop_replacement)


def group_trip_stop_routes():
    # Independent native4 cluster. The two preparation routes exist only on the test app.
    return script('backend/cj_api/tests/stop_http_pg.py', env=_lio_exploration_env())


GROUPS.update(trip_stop_routes=group_trip_stop_routes)


# #2360: the C rich-publisher component harnesses run directly (each selects the old preview
# host itself, as lio_rich_component_pg.py does for rich_selection*). Each builds its own
# private cluster under a temporary directory.
def group_lio_rich_publication():
    return script('backend/draft/tests/rich_publication_pg.py',env=_lio_exploration_env())


def group_lio_rich_undo():
    return script('backend/draft/tests/rich_undo_pg.py',env=_lio_exploration_env())


def group_lio_rich_cards():
    return script('backend/cj_api/tests/lio_rich_cards_pg.py',env=_lio_exploration_env())


GROUPS.update(lio_rich_publication=group_lio_rich_publication,lio_rich_undo=group_lio_rich_undo,
              lio_rich_cards=group_lio_rich_cards)


def group_runtime_actor():
    results = [script('backend/cj_api/tests/' + name) for name in (
        'runtime_actor_pg.py', 'runtime_simulator_dut_pg.py', 'runtime_simulator_requests_pg.py',
        'runtime_simulator_host_pg.py')]
    return 1 if any(results) else 0


GROUPS.update(runtime_actor=group_runtime_actor)


def group_app_smoke_capture():
    return script('backend/cj_api/tests/app_smoke_capture_pg.py')


GROUPS.update(app_smoke_capture=group_app_smoke_capture)


def group_release_export():
    return script('backend/cj_api/tests/release_export_pg.py')


GROUPS.update(release_export=group_release_export)


def group_lio_failed_history():
    # #994: signed failed/unknown follow-up history, Demo and non-Demo scopes.
    pg=Path(os.environ.get('CJ_PG17_BINDIR',bindir()))
    env=dict(clean_env(),CJ_PG_BINDIR=str(pg),PATH=str(pg)+os.pathsep+os.environ['PATH'])
    results=[script('backend/cj_api/tests/'+name,env=env) for name in
             ('lio_failed_history_pg.py','lio_failed_history_nondemo_pg.py')]
    return 1 if any(results) else 0


GROUPS.update(lio_failed_history=group_lio_failed_history)


def group_service_request():
    # #1769: SERVICE-REQUEST@1 store, state machine, retention and account hook on restricted PG.
    return _fresh_runtime_check('service_request',55880,'cj1769_service',
        f'/tmp/cj1769-service-{os.getpid()}','backend/service_request/tests/store_pg.py')


GROUPS.update(service_request=group_service_request)


def group_service_session():
    # #1770: service conversation, server-initiated messages and their concurrency on restricted PG.
    status = _fresh_runtime_check('service_session',55882,'cj1770_session',
        f'/tmp/cj1770-session-{os.getpid()}','backend/service_request/tests/session_pg.py')
    # 0056 on its own (migrated only to 56): nonempty down refused without 0057 in front.
    with cluster('service_session_down56',port=55882,role='cj1770_down56',socket=f'/tmp/cj1770-down56-{os.getpid()}') as config:
        path=WORK/'service_session_down56'/'conninfo.json';path.write_text(json.dumps(config))
        status |= script('backend/service_request/tests/down56_pg.py',env=dict(clean_env(),CJ_E2E_CONNINFO=str(path)))
    return status


GROUPS.update(service_session=group_service_session)


def group_lio_chip():
    # #1727 part 2: one-time chip tickets and the daily question-quota exemption on restricted PG.
    return _fresh_runtime_check('lio_chip',55883,'cj1727_chip',
        f'/tmp/cj1727-chip-{os.getpid()}','backend/cj_api/tests/lio_chip_pg.py')


GROUPS.update(lio_chip=group_lio_chip)


def group_lio_memory_consent():
    # #1970: the account's append-only memory consent record on restricted PG.
    return _fresh_runtime_check('lio_memory_consent',55884,'cj1970_consent',
        f'/tmp/cj1970-consent-{os.getpid()}','backend/cj_api/tests/lio_memory_consent_pg.py')


GROUPS.update(lio_memory_consent=group_lio_memory_consent)


def group_lio_chat_review_consent():
    # #2790: the account's append-only chat review consent record and the export's read on restricted PG.
    return _fresh_runtime_check('lio_chat_review_consent',55897,'cj2790_consent',
        f'/tmp/cj2790-consent-{os.getpid()}','backend/cj_api/tests/lio_chat_review_consent_pg.py')


GROUPS.update(lio_chat_review_consent=group_lio_chat_review_consent)


def group_chat_review_withdraw():
    # #2806: ops-only withdrawal (emailed request) of the chat-review consent: dry run, one appended row, read-backs.
    return _fresh_runtime_check('chat_review_withdraw',55898,'cj2806_withdraw',
        f'/tmp/cj2806-withdraw-{os.getpid()}','backend/cj_api/tests/chat_review_withdraw_pg.py')


GROUPS.update(chat_review_withdraw=group_chat_review_withdraw)


def group_me_profile():
    # #1883 (build 101): the setup profile on restricted PG: own-row only, per-need consent, erasure cascade, down refusal.
    return _fresh_runtime_check('me_profile',55899,'cj1883_profile',
        f'/tmp/cj1883-profile-{os.getpid()}','backend/cj_api/tests/me_profile_pg.py')


GROUPS.update(me_profile=group_me_profile)


def group_lio_muted_reminders():
    # #2852: migration 0074 on restricted PG: closed list, immutable value, erasure with the message, down refusal.
    return _fresh_runtime_check('lio_muted_reminders',55901,'cj2852_muted',
        f'/tmp/cj2852-muted-{os.getpid()}','backend/cj_api/tests/lio_muted_reminders_pg.py')


GROUPS.update(lio_muted_reminders=group_lio_muted_reminders)


def group_me_avatar():
    # #3378: the preset avatar column on restricted PG: own-row only, closed list, erasure cascade, down refusal.
    return _fresh_runtime_check('me_avatar',55902,'cj3378_avatar',
        f'/tmp/cj3378-avatar-{os.getpid()}','backend/cj_api/tests/me_avatar_pg.py')


GROUPS.update(me_avatar=group_me_avatar)


def group_memory_model_0071():
    # #2665: migration 0071 up/down round trip, legacy-row preservation, private-storage scan and restricted roles.
    # The test builds its own private cluster at migration 70.
    return script('backend/memory/tests/model_0071_pg.py')


GROUPS.update(memory_model_0071=group_memory_model_0071)


def group_trip_autosave():
    # #1994 (ADR-0012): item origin, tombstones, Lio write comparison and undo window on restricted PG.
    return _fresh_runtime_check('trip_autosave',55888,'cj1994_autosave',
        f'/tmp/cj1994-autosave-{os.getpid()}','backend/trip/tests/autosave_pg.py')


GROUPS.update(trip_autosave=group_trip_autosave)


def group_trip_journey():
    # #2644 (ADR-0014): journey tables (0068), adoption by copy and the journey store on restricted PG.
    return _fresh_runtime_check('trip_journey',55896,'cj2644_journey',
        f'/tmp/cj2644-journey-{os.getpid()}','backend/trip/tests/journey_pg.py')


GROUPS.update(trip_journey=group_trip_journey)


def group_trip_journey_ops():
    # #2644 P4-d (ADR-0014): App edits, Lio proposals, jc1 confirmation and acceptance on restricted PG.
    return _fresh_runtime_check('trip_journey_ops',55897,'cj2644_journey_ops',
        f'/tmp/cj2644-jops-{os.getpid()}','backend/trip/tests/journey_ops_pg.py')


GROUPS.update(trip_journey_ops=group_trip_journey_ops)


def group_service_ops():
    # #1771: operations console (App session + staff roster, cj_ops_console role, staff audit) on restricted PG.
    return _fresh_runtime_check('service_ops',55887,'cj1771_ops',
        f'/tmp/cj1771-ops-{os.getpid()}','backend/service_request/tests/ops_pg.py')


GROUPS.update(service_ops=group_service_ops)


def group_signin_schema():
    # #1883 (ADR-0011): 0063 sign-in tables, cj_signin_worker boundary, erasure and retention on restricted PG.
    return _fresh_runtime_check('signin_schema',55889,'cj1883_signin',
        f'/tmp/cj1883-signin-{os.getpid()}','backend/auth/tests/signin_schema_pg.py')


GROUPS.update(signin_schema=group_signin_schema)


def group_formal_signin():
    # #1883 (ADR-0011): worker sign-in logic (tokens, codes, merge, admission, pool, erasure race) on restricted PG.
    return _fresh_runtime_check('formal_signin',55890,'cj1883_formal',
        f'/tmp/cj1883-formal-{os.getpid()}','backend/auth/tests/formal_signin_pg.py')


GROUPS.update(formal_signin=group_formal_signin)


def group_signin_password():
    # #2540 (ADR-0013): 0065 password table and session-floor exception, password sign-in/setup logic on restricted PG.
    return _fresh_runtime_check('signin_password',55893,'cj2540_password',
        f'/tmp/cj2540-password-{os.getpid()}','backend/auth/tests/signin_password_pg.py')


GROUPS.update(signin_password=group_signin_password)


def group_signin_admin():
    # #1883 user admin P1: 0066 staff admin role boundary, account list and email lookup with audit, retention, down.
    return _fresh_runtime_check('signin_admin',55894,'cj1883_admin',
        f'/tmp/cj1883-admin-{os.getpid()}','backend/auth/tests/signin_admin_pg.py')


GROUPS.update(signin_admin=group_signin_admin)


def group_signin_admin_actions():
    # #1883 user admin P3: 0067 one guard for three roles, staff end sessions/suspend/resume with audit, admission,
    # erasure race, down.
    return _fresh_runtime_check('signin_admin_actions',55895,'cj1883_actions',
        f'/tmp/cj1883-actions-{os.getpid()}','backend/auth/tests/signin_admin_actions_pg.py')


GROUPS.update(signin_admin_actions=group_signin_admin_actions)


def group_memory_sensitive_count():
    # #2067: HK read-only count of health/religion memory items (counts only, READ ONLY, refuses an RLS-hidden role);
    # #3019: the same script then runs signin_pool_memory_count_pg.py (s-signin-hk.py pool-memory's counts).
    return _fresh_runtime_check('memory_sensitive_count',55891,'cj2067_count',
        f'/tmp/cj2067-count-{os.getpid()}','backend/cj_api/tests/memory_sensitive_count_pg.py')


GROUPS.update(memory_sensitive_count=group_memory_sensitive_count)


def group_memory_r1a_readback():
    # #2665: R-1a read-only readback before 0071 (counts only, READ ONLY, refuses an RLS-hidden role).
    return _fresh_runtime_check('memory_r1a_readback',55896,'cj2665_readback',
        f'/tmp/cj2665-readback-{os.getpid()}','backend/cj_api/tests/memory_r1a_readback_pg.py')


GROUPS.update(memory_r1a_readback=group_memory_r1a_readback)


def group_memory_erasure_recover():
    # #3029: the one-off recovery of the 5 stuck HK memory erasures (A select + B tool) with fault injection.
    return _fresh_runtime_check('memory_erasure_recover',55897,'cj3029_recover',
        f'/tmp/cj3029-recover-{os.getpid()}','backend/memory_withdrawal/tests/erasure_recover_pg.py')


GROUPS.update(memory_erasure_recover=group_memory_erasure_recover)


def group_memory_erasure_recover_s20():
    # #3029, 12-11: the five HK erasures were made on S20 (registry ba8f35b1, inventory without signin-staff-audit).
    return _fresh_runtime_check('memory_erasure_recover_s20',55898,'cj3029_recover_s20',
        f'/tmp/cj3029-recover-s20-{os.getpid()}','backend/memory_withdrawal/tests/erasure_recover_s20_pg.py')


GROUPS.update(memory_erasure_recover_s20=group_memory_erasure_recover_s20)


def group_roadbook_cache():
    # #1607: 0064 public place cache: runtime/cleanup boundary, PgRoadbookCache via LocalDatabase, retention, down.
    return _fresh_runtime_check('roadbook_cache',55892,'cj1607_roadbook',
        f'/tmp/cj1607-roadbook-{os.getpid()}','backend/cj_api/tests/roadbook_cache_pg.py')


GROUPS.update(roadbook_cache=group_roadbook_cache)


def group_lio_turn_trace():
    # #2646: 0069 RUN trace: PgSink writes via LocalDatabase, RLS/column grants, read-only views, retention, erasure, down.
    return _fresh_runtime_check('lio_turn_trace',55896,'cj2646_trace',
        f'/tmp/cj2646-trace-{os.getpid()}','backend/trace/tests/trace_pg.py')


GROUPS.update(lio_turn_trace=group_lio_turn_trace)


def group_multiturn_local():
    """#2647: multi-turn regression executor against the local product chain, fixture model only."""
    return script('eval/multiturn/tests/local_chain_pg.py')


GROUPS.update(multiturn_local=group_multiturn_local)


def group_memory_mask_removal():
    """#2643: a stopped or deleted memory, its source message and the replies that quoted it stay out of later model input."""
    return script('eval/multiturn/tests/memory_removal_pg.py')


GROUPS.update(memory_mask_removal=group_memory_mask_removal)


def group_memory_mask_booking():
    """#2643: booking words cannot carry a stopped memory back in; signed PG17 regression, fixture model only."""
    return script('backend/cj_api/tests/test_lio_booking_removal_mask.py')


GROUPS.update(memory_mask_booking=group_memory_mask_booking)


def group_cleanup_complete_stable():
    """#3031: a complete cleanup operation is final under registry drift; unfinished ones still latch."""
    status = _fresh_runtime_check('cleanup_complete_stable', 55525, 'cj3031_stable',
        f'/tmp/cj3031-stable-{os.getpid()}', 'backend/cleanup/tests/complete_stable_pg.py')
    status |= _fresh_runtime_check('cleanup_complete_account', 55527, 'cj3031_account',
        f'/tmp/cj3031-account-{os.getpid()}', 'backend/cj_api/tests/account_complete_drift_pg.py')
    status |= _fresh_runtime_check('cleanup_complete_memory', 55529, 'cj3031_memory',
        f'/tmp/cj3031-memory-{os.getpid()}', 'backend/memory_withdrawal/tests/erasure_complete_drift_pg.py')
    return status


GROUPS.update(cleanup_complete_stable=group_cleanup_complete_stable)


def group_commerce_core():
    """#3628 (ADR-0018 Wave C1): migration 0078 three-ledger tables, RLS, append-only ledger and erasure de-link."""
    return script('backend/cj_api/tests/commerce_core_pg.py')


GROUPS.update(commerce_core=group_commerce_core)


def group_commerce_p2_foundation():
    """#3633 (ADR-0018 Wave C5): migration 0079 experience deposits, pharmacist-gated meds, and expense receipts."""
    return script('backend/cj_api/tests/commerce_p2_foundation_pg.py')


GROUPS.update(commerce_p2_foundation=group_commerce_p2_foundation)


def group_workbench_readonly_rls():
    """#3650 F1-3: migration 0080 least-privilege read-only RLS roles for OPS-METRICS.1 and OPS-FEEDBACK.1."""
    return script('backend/cj_api/tests/workbench_readonly_rls_pg.py')


GROUPS.update(workbench_readonly_rls=group_workbench_readonly_rls)


def group_cj_account_roster():
    """#2563 (ADR-0019): migration 0081 cj_account roster, backfill, >256 dynamic accounts, RLS isolation, erasure and down guard."""
    return script('backend/auth/tests/cj_account_roster_pg.py')


GROUPS.update(cj_account_roster=group_cj_account_roster)


def group_v4_focus_schema_rls():
    """#3653 (Build 109 Phase 1-A): migrations 0082..0084 v4 Focus-First schema, RLS, provenance closure, cleanup & restore pins."""
    return script('backend/storage/tests/v4_focus_schema_rls_pg.py')


GROUPS.update(v4_focus_schema_rls=group_v4_focus_schema_rls)


def group_lio_v4_pg_integration():
    """#2969 (Build 109 Phase 1 Integration): real PG 17.11 E2E integration of 0082..0084, lio_v4 barriers/permits/privacy & /v2/turns."""
    return script('backend/cj_api/tests/lio_v4_pg_integration_pg.py')


GROUPS.update(lio_v4_pg_integration=group_lio_v4_pg_integration)


def group_m5_prelaunch_security_penetration():
    """#3653 (M5 Pre-Launch): PG 17.11 6/8/10/12 concurrency stress, supplier failover/rollback, RLS & PII erasure penetration."""
    return script('backend/cj_api/tests/m5_prelaunch_security_penetration_pg.py')


GROUPS.update(m5_prelaunch_security_penetration=group_m5_prelaunch_security_penetration)


# CI minutes per group: median of ci runs 51124383276, 51136162874 and 51209584425 on
# 2026-12-22/2026-12-23 (ubuntu-latest, eatmydata, two lanes per runner; all 148 groups measured).
# Groups under 0.15 minutes (including migrations at 0.04m) stay on DEFAULT_MINUTES = 0.1.
# Used only to balance --shard; every group still runs on exactly one shard.
# Refresh from the "pg suite timings" lines each lane prints.
MINUTES = {
    'lio_projection': 11.8, 'e2e': 10.5, 'hk_typed_worker': 10.5, 'lio_exploration_qualified_production': 6.6,
    'scoped_runtime': 6.2, 'lio_pipeline_replan': 5.5, 'memory_run': 5.2, 'lio_calendar': 5.1,
    'memory_typed': 4.7, 'real_services': 4.5, 'lio_pipeline_revision_undo': 4.1, 'memory_mask_removal': 3.9,
    'lio_exploration_qualified_natural': 3.6, 'memory_decision': 3.6, 'trip_manual': 3.4, 'background_v3': 3.3,
    'lio_exploration_qualified_wording': 3.3, 'travel_message': 3.3, 'memory_erasure_api': 3.1, 'lio_exploration_rich_selection': 2.7,
    'lio_exploration_qualified_provider_unavailable': 2.6, 'lio_exploration_qualified_duration5': 2.4, 'registered_exit': 2.2, 'lio_rich_cards': 2.1,
    'memory_ending_worker': 2.0, 'lio_exploration_rich_provider': 1.9, 'lio_rich_publication': 1.9, 'needs_actions': 1.9,
    'lio_exploration_qualified_route_sources': 1.7, 'lio_exploration_rich_source': 1.6, 'lio_failed_history': 1.6, 'scoped_result': 1.6,
    'lio_exploration_flow': 1.5, 'lio_exploration_providers': 1.4, 'local_run_host': 1.4, 'memory_publication': 1.3,
    'runtime_actor': 1.3, 'trip_stop_replacement': 1.3, 'trip_stop_routes': 1.3, 'lio_rich_undo': 1.2,
    'memory_mask_booking': 1.2, 'edit_memory': 0.9, 'lio_exploration_rich_selection_undo': 0.8, 'memory_auto_ending': 0.8,
    'trip_calendar': 0.8, 'fact_tool': 0.7, 'memory_trip_erasure': 0.7, 'needs_trip': 0.7,
    'multiturn_local': 0.6, 'structured_read': 0.6, 'trip_journey_ops': 0.6, 'hk_cloud_rehearsal': 0.5,
    'hk_recovery': 0.5, 'place_draft_source': 0.5, 'place_tool': 0.5, 'signin_password': 0.5,
    'cleanup_complete_stable': 0.4, 'feasibility_domain': 0.4, 'feasibility_runtime': 0.4, 'lio_chip': 0.4,
    'memory_decision_evidence': 0.4, 'memory_erasure_recover': 0.4, 'memory_erasure_recover_s20': 0.4, 'memory_incremental_worker': 0.4,
    'message_source': 0.4, 'needs_runtime': 0.4, 'supabase_pool_reset': 0.4, 'trip': 0.4,
    'background_jobs': 0.3, 'background_limits': 0.3, 'deploy_recovery': 0.3, 'device_completion': 0.3,
    'domain_runners': 0.3, 'hk_backup_online': 0.3, 'lio_timeline_status': 0.3, 'local_budget_exit': 0.3,
    'memory_payload': 0.3, 'runtime_fixture_boundary': 0.3, 'app_smoke_capture': 0.2, 'hk_typed_memory': 0.2,
    'lio_trip_save_host': 0.2, 'memory': 0.2, 'memory_account_cleanup': 0.2, 'release_export': 0.2,
    'runtime_cancel': 0.2, 'runtime_fixture_observer': 0.2, 'trip_autosave': 0.2,
}
DEFAULT_MINUTES = 0.1


def shard_plan(count):
    """Partition every group into `count` shards, longest first onto the least-loaded shard."""
    if count < 1:
        raise SystemExit('shard count must be positive')
    weight = lambda name: MINUTES.get(name, DEFAULT_MINUTES)
    loads, plan = [0.0] * count, [[] for _ in range(count)]
    for name in sorted(GROUPS, key=lambda name: (-weight(name), name)):
        index = min(range(count), key=lambda i: (loads[i], i))
        plan[index].append(name)
        loads[index] += weight(name)
    order = {name: i for i, name in enumerate(GROUPS)}
    plan = [sorted(names, key=order.__getitem__) for names in plan]
    flat = [name for names in plan for name in names]
    if len(flat) != len(GROUPS) or set(flat) != set(GROUPS):
        raise SystemExit('shard plan must run every group exactly once')
    return plan


def main(argv):
    if argv[:1] == ['--plan']:
        plan = shard_plan(int(argv[1]))
        print(json.dumps([{'minutes': round(sum(MINUTES.get(n, DEFAULT_MINUTES) for n in names), 1),
                           'groups': names} for names in plan], indent=1))
        return 0
    if argv[:1] == ['--shard']:
        index, count = map(int, argv[1].split('/'))
        if not 0 <= index < count:
            raise SystemExit(f'shard index {index} outside 0..{count - 1}')
        names = shard_plan(count)[index]
        print(f'pg suite shard {index}/{count}: {len(names)} of {len(GROUPS)} groups: '
              + ' '.join(names), flush=True)
    else:
        names = argv or list(GROUPS)
    results, timings = {}, {}
    for name in names:
        print(f'::group::pg suite {name}', flush=True)
        started = time.monotonic()
        try:
            results[name] = GROUPS[name]()
        except Exception as error:  # report and continue with remaining groups
            print(f'::error::pg suite {name}: {type(error).__name__}: {error}', flush=True)
            results[name] = 1
        timings[name] = round((time.monotonic() - started) / 60, 2)
        print('::endgroup::', flush=True)
    print('pg suite timings (minutes): ' + json.dumps(timings))
    print(json.dumps(results))
    return 1 if any(results.values()) else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
