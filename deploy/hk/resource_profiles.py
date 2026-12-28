"""HK container resource & PG17 memory profiles (2C8G steady-state + one-click 4C16G scale-up, B110-1 #I06).

Pure stdlib implementation (no third-party YAML dependency) so it imports cleanly in minimal
production images without adding dependencies.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys

HK_DIR = Path(__file__).resolve().parent
PG_PROFILE_ENV = 'CJ_HK_PG_PROFILE'
_MEM_RE = re.compile(r'^([1-9][0-9]*)([mgMG])$')


@dataclass(frozen=True)
class ServiceBudget:
    mem_mb: int
    cpus: float


@dataclass(frozen=True)
class PgTuning:
    max_connections: int
    shared_buffers_mb: int
    effective_cache_size_mb: int
    work_mem_mb: int

    def postgres_args(self) -> tuple[str, ...]:
        return (
            '-c', f'max_connections={self.max_connections}',
            '-c', f'shared_buffers={self.shared_buffers_mb}MB',
            '-c', f'effective_cache_size={self.effective_cache_size_mb}MB',
            '-c', f'work_mem={self.work_mem_mb}MB',
        )


@dataclass(frozen=True)
class ResourceProfile:
    name: str
    host_vcpus: int
    host_ram_mb: int
    compose_overlay: str
    postgres: ServiceBudget
    api: ServiceBudget
    worker: ServiceBudget
    caddy: ServiceBudget
    pg: PgTuning
    api_processes: int
    api_pool_size: int
    worker_pool_size: int
    worker_scope_concurrency: int
    ops_connection_reserve: int
    session_reuse_peak_connections: int = 2

    @property
    def total_container_mem_mb(self) -> int:
        return self.postgres.mem_mb + self.api.mem_mb + self.worker.mem_mb + self.caddy.mem_mb

    @property
    def total_db_connections(self) -> int:
        # api_processes * api_pool + worker_pool + 1 dedicated LISTEN session + operator/backup reserve
        return (self.api_processes * self.api_pool_size) + self.worker_pool_size + 1 + self.ops_connection_reserve

    @property
    def effective_worker_concurrency(self) -> int:
        return max(1, min(self.worker_scope_concurrency, self.worker_pool_size // self.session_reuse_peak_connections))


PROFILES: dict[str, ResourceProfile] = {
    '2c8g': ResourceProfile(
        name='2c8g',
        host_vcpus=2,
        host_ram_mb=8192,
        compose_overlay='compose.profile-2c8g.yaml',
        postgres=ServiceBudget(mem_mb=1536, cpus=1.0),
        api=ServiceBudget(mem_mb=1024, cpus=0.75),
        worker=ServiceBudget(mem_mb=1536, cpus=1.0),
        caddy=ServiceBudget(mem_mb=192, cpus=0.25),
        pg=PgTuning(max_connections=150, shared_buffers_mb=384, effective_cache_size_mb=1024, work_mem_mb=4),
        api_processes=1,
        api_pool_size=8,
        worker_pool_size=16,
        worker_scope_concurrency=4,
        ops_connection_reserve=15,
    ),
    '4c16g': ResourceProfile(
        name='4c16g',
        host_vcpus=4,
        host_ram_mb=16384,
        compose_overlay='compose.profile-4c16g.yaml',
        postgres=ServiceBudget(mem_mb=4096, cpus=2.0),
        api=ServiceBudget(mem_mb=2048, cpus=1.5),
        worker=ServiceBudget(mem_mb=2048, cpus=2.0),
        caddy=ServiceBudget(mem_mb=256, cpus=0.5),
        pg=PgTuning(max_connections=250, shared_buffers_mb=2048, effective_cache_size_mb=6144, work_mem_mb=8),
        api_processes=2,
        api_pool_size=16,
        worker_pool_size=64,
        worker_scope_concurrency=16,
        ops_connection_reserve=25,
    ),
}


def get_profile(name: str) -> ResourceProfile:
    if type(name) is not str or name not in PROFILES:
        raise ValueError(f'unknown_hk_resource_profile expected={sorted(PROFILES)}')
    return PROFILES[name]


def active_pg_tuning_args(environ=None) -> tuple[str, ...]:
    """Return PG17 `-c` flags for CJ_HK_PG_PROFILE; absent keeps legacy default args unchanged."""
    source = os.environ if environ is None else environ
    raw = source.get(PG_PROFILE_ENV)
    if raw is None:
        return ()
    return get_profile(raw).pg.postgres_args()


def parse_mem_mb(raw: str) -> int:
    match = _MEM_RE.fullmatch(raw.strip().strip('"\''))
    if match is None:
        raise ValueError(f'invalid_mem_limit:{raw}')
    amount = int(match.group(1))
    unit = match.group(2).lower()
    return amount * 1024 if unit == 'g' else amount


def parse_overlay_services(text: str) -> dict[str, dict[str, object]]:
    """Minimal deterministic parser for the flat compose.profile-*.yaml schema."""
    services: dict[str, dict[str, object]] = {}
    in_services = False
    current_service: str | None = None
    in_env = False
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith('#'):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(' '))
        stripped = raw_line.strip()
        if indent == 0:
            in_services = stripped == 'services:'
            current_service = None
            in_env = False
            continue
        if not in_services:
            continue
        if indent == 2 and stripped.endswith(':'):
            current_service = stripped[:-1]
            services[current_service] = {'environment': {}}
            in_env = False
            continue
        if current_service is None:
            continue
        if indent == 4:
            if stripped == 'environment:':
                in_env = True
                continue
            in_env = False
            key, sep, val = stripped.partition(':')
            if sep:
                services[current_service][key.strip()] = val.strip().strip('"\'')
        elif indent == 6 and in_env:
            key, sep, val = stripped.partition(':')
            if sep:
                env_map = services[current_service]['environment']
                assert isinstance(env_map, dict)
                env_map[key.strip()] = val.strip().strip('"\'')
    return services


def validate_profile_overlay(profile_name: str, *, hk_dir: Path = HK_DIR) -> dict[str, object]:
    """Validate that the committed compose overlay matches the canonical ResourceProfile and safety bounds."""
    profile = get_profile(profile_name)
    overlay_path = hk_dir / profile.compose_overlay
    if not overlay_path.is_file():
        raise FileNotFoundError(f'missing resource profile overlay: {overlay_path}')
    parsed = parse_overlay_services(overlay_path.read_text(encoding='utf-8'))
    expected_services = {
        'postgres': profile.postgres,
        'api': profile.api,
        'worker': profile.worker,
        'caddy': profile.caddy,
    }
    if set(parsed) != set(expected_services):
        raise ValueError(f'profile_service_set_mismatch:{sorted(parsed)}')

    # Security boundary check: overlays must NEVER weaken hardening keys.
    raw_text = overlay_path.read_text(encoding='utf-8')
    for forbidden in ('privileged:', 'cap_add:', 'read_only: false', 'user: "0', 'network_mode: host'):
        if forbidden in raw_text:
            raise ValueError(f'profile_weakens_container_hardening:{forbidden}')

    for svc_name, budget in expected_services.items():
        svc = parsed[svc_name]
        mem = parse_mem_mb(str(svc.get('mem_limit', '')))
        cpus = float(str(svc.get('cpus', '0')))
        if mem != budget.mem_mb:
            raise ValueError(f'{svc_name}_mem_mismatch expected={budget.mem_mb} got={mem}')
        if abs(cpus - budget.cpus) > 1e-6:
            raise ValueError(f'{svc_name}_cpus_mismatch expected={budget.cpus} got={cpus}')

    # Validate RAM & PG headroom invariants.
    if profile.total_container_mem_mb > int(profile.host_ram_mb * 0.80):
        raise ValueError('container_ram_exceeds_80pct_host_budget')
    if profile.pg.shared_buffers_mb > int(profile.postgres.mem_mb * 0.50):
        raise ValueError('pg_shared_buffers_exceeds_50pct_container_mem')
    if profile.total_db_connections > profile.pg.max_connections:
        raise ValueError('db_pool_connections_exceed_pg_max_connections')

    # Validate overlay env alignment with profile pool/concurrency/notify/reuse knobs.
    pg_env = parsed['postgres']['environment']
    api_env = parsed['api']['environment']
    worker_env = parsed['worker']['environment']
    assert isinstance(pg_env, dict) and isinstance(api_env, dict) and isinstance(worker_env, dict)
    if pg_env.get(PG_PROFILE_ENV) != profile.name:
        raise ValueError('postgres_profile_env_mismatch')
    if int(api_env.get('CJ_API_PROCESSES', '0')) != profile.api_processes:
        raise ValueError('api_processes_mismatch')
    if int(api_env.get('CJ_BETA_DB_POOL_SIZE', '0')) != profile.api_pool_size:
        raise ValueError('api_pool_size_mismatch')
    if int(worker_env.get('CJ_BETA_DB_POOL_SIZE_WORKER', '0')) != profile.worker_pool_size:
        raise ValueError('worker_pool_size_mismatch')
    if int(worker_env.get('CJ_WORKER_SCOPE_CONCURRENCY', '0')) != profile.worker_scope_concurrency:
        raise ValueError('worker_scope_concurrency_mismatch')
    if api_env.get('CJ_MESSAGE_DELIVERY_NOTIFY') != '1' or worker_env.get('CJ_WORKER_DELIVERY_NOTIFY') != '1':
        raise ValueError('delivery_notify_must_be_enabled_in_scale_profile')
    if worker_env.get('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF') != '1':
        raise ValueError('adaptive_backoff_must_be_enabled_in_scale_profile')
    if worker_env.get('CJ_WORKER_DB_SESSION_REUSE') != '1':
        raise ValueError('db_session_reuse_must_be_enabled_in_scale_profile')

    return {
        'profile': profile.name,
        'overlay': str(overlay_path.name),
        'host_ram_mb': profile.host_ram_mb,
        'total_container_mem_mb': profile.total_container_mem_mb,
        'ram_headroom_mb': profile.host_ram_mb - profile.total_container_mem_mb,
        'total_db_connections': profile.total_db_connections,
        'pg_max_connections': profile.pg.max_connections,
        'effective_worker_concurrency': profile.effective_worker_concurrency,
        'pg_args': list(profile.pg.postgres_args()),
        'status': 'OK',
    }


def compose_files(profile_name: str) -> tuple[str, ...]:
    profile = get_profile(profile_name)
    return (
        'deploy/hk/compose.yaml',
        'deploy/hk/compose.local-pg.yaml',
        f'deploy/hk/{profile.compose_overlay}',
    )


def compose_command(profile_name: str, *, env_file: str = 'compose.env', action: tuple[str, ...] = ('up', '-d')) -> list[str]:
    cmd = ['docker', 'compose', '--env-file', env_file]
    for path in compose_files(profile_name):
        cmd.extend(['-f', path])
    cmd.extend(action)
    return cmd


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Validate and emit one-click HK 2C8G / 4C16G docker compose commands.')
    parser.add_argument('--profile', choices=sorted(PROFILES), required=True)
    parser.add_argument('--check', action='store_true', help='Validate profile overlay invariants.')
    parser.add_argument('--print-command', action='store_true', help='Print one-click docker compose command.')
    args = parser.parse_args(argv)
    report = validate_profile_overlay(args.profile)
    if args.print_command:
        print(' '.join(compose_command(args.profile)))
        return 0
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
