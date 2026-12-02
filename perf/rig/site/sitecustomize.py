"""Rig-only: lift the *global* production allowance/CNY ceilings of the authorization journal.

The HK journal caps total model calls (~9.9k), AMap place/route/weather calls (1200/600/200) and CNY ceilings; a
load test would hit those caps long before any CPU/DB limit, which says nothing about throughput. Everything else
(journal locking, fsync, anchor rewrite per outflow, per-call admission) stays exactly as shipped.
"""
import os

if os.environ.get('RIG_LIFT_LIMITS') == '1':
    import cj_usage.authorization_budget as b
    b.LIMITS = {k: (10**9, v[1]) for k, v in b.LIMITS.items()}
    b.MODEL_STOP_CNY = b.MODEL_TOTAL_CNY = b.TOOL_STOP_CNY = b.TOOL_TOTAL_CNY = 10**9

# ---- what-if switches: estimate a candidate fix before it is written (never in production images) ----
if os.environ.get('RIG_WHATIF_CACHE_VERSIONS') == '1':
    # checkpoint.versions() re-reads and re-hashes all migration files on every call (13x per request, 6x per worker pass).
    import deploy.hk.checkpoint as _checkpoint
    _cache = []

    def _versions():
        if not _cache:
            _cache.append(_orig())
        return list(_cache[0])
    _orig = _checkpoint.versions
    _checkpoint.versions = _versions

if os.environ.get('RIG_WHATIF_PEAK'):
    # CJ_WORKER_SCOPE_CONCURRENCY is capped at pool_size // PEAK_CONNECTIONS (7); pool max is 8, so effective concurrency is always 1.
    import cj_api.worker_concurrency as _wc
    _wc.PEAK_CONNECTIONS = int(os.environ['RIG_WHATIF_PEAK'])

if os.environ.get('RIG_WHATIF_POOL'):
    # Pool bound is 1..8 in code (SupabaseTestDatabase + configuration regex). Rebuild the pool bigger after construction.
    import cj_api.supabase_test_database as _db
    _init = _db.SupabaseTestDatabase.__init__

    def _init_big(self, *a, **kw):
        _init(self, *a, **kw)
        if self._pool is not None:
            from psycopg_pool import ConnectionPool
            size = int(os.environ['RIG_WHATIF_POOL'])
            self._pool.close()
            self._pool = ConnectionPool(connection_class=_db._TimedConnection,
                                        kwargs=dict(self.conninfo, autocommit=True, prepare_threshold=None),
                                        min_size=0, max_size=size, max_waiting=max(32, size * 4), timeout=10,
                                        max_lifetime=900, max_idle=60, open=True, name='hk-beta-runtime-whatif')
    _db.SupabaseTestDatabase.__init__ = _init_big

if os.environ.get('RIG_WHATIF_MAX_CONC'):
    # Allow CJ_WORKER_SCOPE_CONCURRENCY above the coded maximum of 4 (capacity what-if only).
    import cj_api.worker_concurrency as _wc2
    _wc2.MAX_CONCURRENCY = int(os.environ['RIG_WHATIF_MAX_CONC'])
