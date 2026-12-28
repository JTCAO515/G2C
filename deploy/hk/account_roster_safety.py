"""Runtime safety verification gate for CJ_ACCOUNT_ROSTER_ENABLED=on (B110-1, #I06, ADR-0019).

Verifies and solidifies every precondition required before enabling dynamic DB-backed accounts
(`public.cj_account`, migration 0081) on HK beyond the legacy 256 static pool cap:

1. Database target must be `hk-local`.
2. Schema version >= 81 (and not inside an incomplete chain) with verified signed anchors.
3. Dedicated `CJ_SIGNIN_WORKER_URI` (`formal_signin.DATABASE_ENV`) configured for `cj_signin_worker`
   roster callbacks.
4. Empty-polling protection active (`CJ_MESSAGE_DELIVERY_NOTIFY=1`, `CJ_WORKER_DELIVERY_NOTIFY=1`,
   and adaptive backoff or bounded idle backoff >= 5s) so scaled rosters do not hammer idle account scans.
5. Full S01 DB connection budget fits within `pg_max_connections` (including API rolling-reload overlap,
   dedicated `worker_lease` sessions, `LISTEN`, `cj_signin_worker`, `cj_trace`, and ops reserve) with
   `CJ_WORKER_DB_SESSION_REUSE=1`.
6. Switch governance: `CJ_ACCOUNT_ROSTER_ENABLED`, `CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF`, and
   `CJ_WORKER_DB_SESSION_REUSE` are registered in `hot_switches.HOT` with strict validators.
7. Real PG17 live-database assertion helper (`verify_pg_roster_safety`) checking FORCE RLS on
   `public.cj_account`, NOLOGIN `cj_account_provisioner`, zero DELETE/TRUNCATE/INSERT for
   `cj_m1_runtime`, and `EXECUTE` grant on `cj_account_provision_dynamic` for `cj_signin_worker`.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Mapping

from . import configuration, hot_switches
from .formal_signin import DATABASE_ENV as SIGNIN_WORKER_URI_ENV
from .resource_profiles import PROFILES, compute_s01_db_connections, get_profile
from .schema_chain import inside_chain

MIN_ROSTER_SCHEMA_VERSION: int = 81


@dataclass(frozen=True)
class SafetyCheck:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class RosterSafetyReport:
    safe: bool
    checks: tuple[SafetyCheck, ...]
    blockers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'safe': self.safe,
            'blockers': list(self.blockers),
            'checks': [{'name': c.name, 'passed': c.passed, 'detail': c.detail} for c in self.checks],
        }


def assess_account_roster_safety(
    env: Mapping[str, str],
    *,
    schema_version: int,
    profile_name: str = '2c8g',
    signed_anchor_versions: set[int] | frozenset[int] | None = None,
) -> RosterSafetyReport:
    """Evaluate all static/runtime safety preconditions for CJ_ACCOUNT_ROSTER_ENABLED=on (fail-closed)."""
    checks: list[SafetyCheck] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append(SafetyCheck(name=name, passed=bool(passed), detail=detail))

    # 1. Switch value & governance registration
    raw_switch = env.get('CJ_ACCOUNT_ROSTER_ENABLED', 'off')
    switch_valid = raw_switch in ('on', 'off')
    switch_on = raw_switch == 'on'
    gov_ok = (
        'CJ_ACCOUNT_ROSTER_ENABLED' in hot_switches.HOT.get('api', frozenset())
        and 'CJ_ACCOUNT_ROSTER_ENABLED' in hot_switches.HOT.get('worker', frozenset())
        and 'CJ_ACCOUNT_ROSTER_ENABLED' not in configuration.COMMON_ENV_NAMES
        and 'CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF' in hot_switches.HOT.get('worker', frozenset())
        and 'CJ_WORKER_DB_SESSION_REUSE' in hot_switches.HOT.get('worker', frozenset())
        and hot_switches.valid_value('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
        and hot_switches.valid_value('CJ_ACCOUNT_ROSTER_ENABLED', 'off')
        and not hot_switches.valid_value('CJ_ACCOUNT_ROSTER_ENABLED', 'true')
        and hot_switches.valid_value('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', '1')
        and hot_switches.valid_value('CJ_WORKER_DB_SESSION_REUSE', '1')
    )
    add('switch_governance', switch_valid and gov_ok,
        f'value={raw_switch!r} hot_registered={gov_ok}')

    # 2. Target must be hk-local
    db_target = env.get('CJ_BETA_DB_TARGET', '')
    add('hk_local_target', db_target == 'hk-local', f'db_target={db_target!r}')

    # 3. Schema version >= 81 and not inside an unsealed chain
    schema_ok = isinstance(schema_version, int) and schema_version >= MIN_ROSTER_SCHEMA_VERSION and not inside_chain(schema_version)
    if schema_ok and signed_anchor_versions is not None:
        schema_ok = 81 in signed_anchor_versions and schema_version in signed_anchor_versions
    add('schema_0081_ready', schema_ok, f'schema_version={schema_version}')

    # 4. Dedicated cj_signin_worker DB URI present (exact formal_signin.DATABASE_ENV = CJ_SIGNIN_WORKER_URI)
    worker_uri = env.get(SIGNIN_WORKER_URI_ENV, '')
    worker_uri_ok = isinstance(worker_uri, str) and bool(worker_uri.strip())
    add('signin_worker_uri_present', worker_uri_ok,
        'present' if worker_uri_ok else f'missing_{SIGNIN_WORKER_URI_ENV}')

    # 5. Anti-empty-polling guard active (prevents idle scan pressure when accounts exceed 256)
    msg_notify = env.get('CJ_MESSAGE_DELIVERY_NOTIFY') == '1'
    wrk_notify = env.get('CJ_WORKER_DELIVERY_NOTIFY') == '1'
    adaptive = env.get('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF') == '1'
    idle_backoff_raw = env.get('CJ_WORKER_IDLE_BACKOFF_SECONDS', '1')
    idle_backoff_ok = idle_backoff_raw.isdigit() and int(idle_backoff_raw) >= 5
    polling_safe = msg_notify and wrk_notify and (adaptive or idle_backoff_ok)
    add('anti_empty_polling_guard', polling_safe,
        f'msg_notify={msg_notify} wrk_notify={wrk_notify} adaptive={adaptive} idle_backoff={idle_backoff_raw}')

    # 6. Resource profile & full S01 DB pool/session-reuse headroom
    try:
        profile = get_profile(profile_name)
    except ValueError:
        add('resource_profile_valid', False, f'unknown_profile={profile_name!r}')
        profile = None
    if profile is not None:
        from cj_api.worker_concurrency import PEAK_CONNECTIONS, REUSED_PEAK_CONNECTIONS

        reuse_on = env.get('CJ_WORKER_DB_SESSION_REUSE') == '1'
        peak_per_turn = REUSED_PEAK_CONNECTIONS if reuse_on else PEAK_CONNECTIONS
        api_procs = int(env.get('CJ_API_PROCESSES', str(profile.api_processes))) if env.get('CJ_API_PROCESSES', str(profile.api_processes)).isdigit() else 0
        api_pool = int(env.get('CJ_BETA_DB_POOL_SIZE', str(profile.api_pool_size))) if env.get('CJ_BETA_DB_POOL_SIZE', str(profile.api_pool_size)).isdigit() else 0
        worker_pool = int(env.get('CJ_BETA_DB_POOL_SIZE_WORKER', str(profile.worker_pool_size))) if env.get('CJ_BETA_DB_POOL_SIZE_WORKER', str(profile.worker_pool_size)).isdigit() else 0
        configured_conc = int(env.get('CJ_WORKER_SCOPE_CONCURRENCY', str(profile.worker_scope_concurrency))) if env.get('CJ_WORKER_SCOPE_CONCURRENCY', str(profile.worker_scope_concurrency)).isdigit() else 0
        total_conns = compute_s01_db_connections(
            api_processes=api_procs,
            api_pool_size=api_pool,
            worker_pool_size=worker_pool,
            worker_scope_concurrency=configured_conc,
            ops_connection_reserve=profile.ops_connection_reserve,
            signin_worker_connections=profile.signin_worker_connections,
            trace_connections=profile.trace_connections,
        )
        effective_conc = max(1, min(configured_conc, worker_pool // peak_per_turn)) if worker_pool >= peak_per_turn and configured_conc > 0 else 0
        pool_ok = (
            api_procs >= 1
            and api_pool >= 1
            and worker_pool >= configured_conc * peak_per_turn
            and total_conns <= profile.pg.max_connections
            and reuse_on
            and effective_conc >= configured_conc
        )
        add('db_pool_and_session_reuse', pool_ok,
            f'profile={profile.name} reuse={reuse_on} total_conns={total_conns}/{profile.pg.max_connections} effective_conc={effective_conc}')

    # 7. Demo subjects env list valid JSON array (may be empty or >256 when roster is on)
    raw_demo = env.get('CJ_BETA_DEMO_SUBJECTS_JSON', '[]')
    demo_ok = False
    demo_detail = 'invalid_json'
    try:
        parsed_demo = json.loads(raw_demo)
        if isinstance(parsed_demo, list) and all(isinstance(s, str) and s.strip() for s in parsed_demo):
            demo_ok = True
            demo_detail = f'canary_count={len(parsed_demo)}'
    except ValueError:
        pass
    add('demo_subjects_json_valid', demo_ok, demo_detail)

    # 8. Explicit confirmation that CJ_ACCOUNT_ROSTER_ENABLED=on is requested
    add('roster_switch_enabled', switch_on, f'value={raw_switch!r}')

    blockers = tuple(c.name for c in checks if not c.passed)
    return RosterSafetyReport(safe=len(blockers) == 0, checks=tuple(checks), blockers=blockers)


def verify_pg_roster_safety(connection: Any) -> RosterSafetyReport:
    """Live PG17 verification of migration 0081 public.cj_account RLS & role hardening."""
    checks: list[SafetyCheck] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append(SafetyCheck(name=name, passed=bool(passed), detail=detail))

    rls_row = connection.execute(
        "SELECT c.relrowsecurity, c.relforcerowsecurity "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = 'cj_account'"
    ).fetchone()
    rls_ok = rls_row == (True, True)
    add('cj_account_force_rls', rls_ok, f'rls={rls_row}')

    prov_row = connection.execute(
        "SELECT rolcanlogin FROM pg_roles WHERE rolname = 'cj_account_provisioner'"
    ).fetchone()
    prov_ok = prov_row == (False,)
    add('provisioner_nologin', prov_ok, f'rolcanlogin={prov_row}')

    runtime_priv = connection.execute(
        "SELECT has_table_privilege('cj_m1_runtime', 'public.cj_account', 'DELETE'), "
        "has_table_privilege('cj_m1_runtime', 'public.cj_account', 'TRUNCATE'), "
        "has_table_privilege('cj_m1_runtime', 'public.cj_account', 'INSERT')"
    ).fetchone()
    runtime_ok = runtime_priv == (False, False, False)
    add('runtime_no_write_or_delete', runtime_ok, f'delete_truncate_insert={runtime_priv}')

    worker_exec = connection.execute(
        "SELECT has_function_privilege('cj_signin_worker', "
        "'public.cj_account_provision_dynamic(text,timestamptz)', 'EXECUTE')"
    ).fetchone()
    worker_ok = worker_exec == (True,)
    add('signin_worker_provision_exec', worker_ok, f'execute={worker_exec}')

    runtime_exec = connection.execute(
        "SELECT has_function_privilege('cj_m1_runtime', "
        "'public.cj_account_provision_dynamic(text,timestamptz)', 'EXECUTE')"
    ).fetchone()
    runtime_no_exec = runtime_exec == (False,)
    add('runtime_no_provision_exec', runtime_no_exec, f'execute={runtime_exec}')

    blockers = tuple(c.name for c in checks if not c.passed)
    return RosterSafetyReport(safe=len(blockers) == 0, checks=tuple(checks), blockers=blockers)


__all__ = [
    'MIN_ROSTER_SCHEMA_VERSION',
    'PROFILES',
    'RosterSafetyReport',
    'SafetyCheck',
    'SIGNIN_WORKER_URI_ENV',
    'assess_account_roster_safety',
    'verify_pg_roster_safety',
]
