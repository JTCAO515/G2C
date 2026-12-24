"""Launch-readiness load, provider failover/rollback, and security drill suite (#3653)."""

from importlib import import_module
from typing import Any

__all__ = [
    'DRY_RUN_DEFAULT',
    'MAX_LOAD_CONCURRENCY',
    'MAX_LOAD_REQUESTS',
    'FailoverDrillSummary',
    'LoadGateThresholds',
    'LoadSample',
    'PercentileReport',
    'PoolCapacityAssessment',
    'ProviderFailoverOrchestrator',
    'ProviderStepOutcome',
    'TargetAuthorizationError',
    'TargetValidation',
    'assess_pool_capacity',
    'classify_supplier_outcome',
    'main',
    'make_http_load_invoker',
    'parse_db_checkout_logs',
    'percentile_nearest_rank',
    'run_concurrent_load_drill',
    'run_failover_and_rollback_drill',
    'run_pool_contention_benchmark',
    'run_security_penetration_smoke',
    'scan_log_lines_for_pii',
    'summarize_samples',
    'validate_target_url',
    'verify_rls_and_erasure_migrations',
    'verify_rollback_plan',
]

_EXPORT_SET: frozenset[str] = frozenset(__all__)


def __getattr__(name: str) -> Any:
    """Lazily load exports from .drills to avoid runpy RuntimeWarning on -m execution."""
    if name in _EXPORT_SET:
        module = import_module('.drills', __name__)
        value = getattr(module, name)
        globals()[name] = value
        return value
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__() -> list[str]:
    return sorted(set(globals()) | _EXPORT_SET)
