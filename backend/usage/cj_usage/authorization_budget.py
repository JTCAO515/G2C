"""M4 authorization ceiling, in addition to (never instead of) the RUN Meter.

One durable intent per original Meter attempt; no retry or financial settlement.
Complete, priceable receipts use public list prices. Unresolved attempts retain
their original hold, and a new attempt must fit its full hold before dispatch.
The operator keeps this journal across releases/restores, outside database dumps.
"""
from cj_strict_json import compact
from contextlib import contextmanager,nullcontext
from datetime import datetime
from functools import lru_cache
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import uuid
from zoneinfo import ZoneInfo

from .authorization_deadlines import boundary,deadline
from .metered_exit import BudgetUnknown

# JT 2026-11-07, #495/6708986558. Keep the previous count limits and unit holds.
# #2565 (JT 2026-12-08 via the coordinator, reminders 137): the shared model call count is ten times the old
# 10000-13, the tool cash ¥2,000 (was ¥500), the model cash unchanged; the coordinator 12-08 also raised Lio's own
# lifetime Gaode counts tenfold (place 1200, route 600, weather 200 before). Each can be overridden in CJ_M4_LIMITS_JSON.
MODEL_STOP_CNY=10000
MODEL_TOTAL_CNY=10000
MODEL_M1_HOLD_CNY=13
LIMITS={'model':(10*(min(MODEL_STOP_CNY,MODEL_TOTAL_CNY)-MODEL_M1_HOLD_CNY),1),
        'place':(12000,1),'route':(6000,1),'weather':(2000,1),'fact':(240,0),
        # #2735 F3-c: the ECB's free daily reference rates (tool.currency.1). No cost and no unit hold; the count only
        # bounds how often the model may ask. Never priced (its receipt names no AMAP endpoint), so it holds 0.
        'currency':(2000,0)}
TOOL_STOP_CNY=10000
TOOL_TOTAL_CNY=2000
# Fixed point in 10^-7 CNY. Gross public prices exclude free quota, discounts
# and cache deductions. These estimates do not settle the supplier invoice.
CNY_SCALE=10_000_000
MODEL_INPUT_PRICE=8
MODEL_OUTPUT_PRICE=27
# Per-token prices (10^-7 CNY) of each fixed M4 supplier, keyed by the receipt's exact
# (model_id, region, endpoint); any other receipt keeps its full hold. Receipts already in the
# journal keep the price of the model that answered them.
#
# Alibaba Cloud DashScope (2026-12-31 all-Qwen production switch, #2969):
#   - All M4 DashScope calls force `enable_thinking=False` and enforce `input_bound=32768` bytes
#     (strictly inside the 0-128K input tier), so non-thinking 0-128K public list prices apply.
#   - Singapore international (`ap-southeast-1`) USD list prices are converted conservatively at
#     7.5 CNY/USD rounded up to integer 10^-7 CNY so `public_launch_runtime.py` (7.0 CNY/USD)
#     never under-counts USD spend against the global daily cost breaker.
#   - `qwen4-max` matches `lab/lib/pricing.ts:21` (CNY 10 / 30 per 1M tokens; thinking/non-thinking same price).
#
# deepseek-flash (JT 2026-12-03, #2299; cold-standby compatibility for historical receipts):
#   peak list price read 2026-12-03 from https://api-docs.deepseek.com/zh-cn/quick_start/pricing,
#   input (cache miss) 2 and output 8 CNY per million tokens.
DASHSCOPE_BEIJING_ENDPOINT='https://dashscope.aliyuncs.com/compatible-mode/v1'
DASHSCOPE_SINGAPORE_ENDPOINT='https://dashscope-intl.aliyuncs.com/compatible-mode/v1'
MODEL_PRICES={
    # DashScope cn-beijing (CNY per 1M tokens × 10 -> 10^-7 CNY/token)
    ('qwen3.8-flash','cn-beijing',DASHSCOPE_BEIJING_ENDPOINT):(MODEL_INPUT_PRICE,MODEL_OUTPUT_PRICE),
    ('qwen-plus','cn-beijing',DASHSCOPE_BEIJING_ENDPOINT):(8,20),
    ('qwen3.7-plus','cn-beijing',DASHSCOPE_BEIJING_ENDPOINT):(8,20),
    ('qwen4-35b-a3b','cn-beijing',DASHSCOPE_BEIJING_ENDPOINT):(4,24),
    ('qwen4-max','cn-beijing',DASHSCOPE_BEIJING_ENDPOINT):(100,300),
    # DashScope ap-southeast-1 international (USD per 1M tokens × 7.5 ceil × 10 -> 10^-7 CNY/token)
    ('qwen3.8-flash','ap-southeast-1',DASHSCOPE_SINGAPORE_ENDPOINT):(12,34),
    ('qwen-plus','ap-southeast-1',DASHSCOPE_SINGAPORE_ENDPOINT):(30,90),
    ('qwen3.7-plus','ap-southeast-1',DASHSCOPE_SINGAPORE_ENDPOINT):(30,90),
    ('qwen4-35b-a3b','ap-southeast-1',DASHSCOPE_SINGAPORE_ENDPOINT):(5,27),
    ('qwen4-max','ap-southeast-1',DASHSCOPE_SINGAPORE_ENDPOINT):(113,338),
    # Legacy cold-standby compatibility (historical ledger rows & replay tests; disabled in production)
    ('deepseek-flash','cn-mainland','https://api.deepseek.com'):(20,80),
}
# Gaode list price, read 2026-12-01 from https://lbs.amap.com/pages/base_service_price and
# https://lbs.amap.com/upgrade: basic search (keyword, around, ID lookup) 30 CNY per 10,000 calls
# with no discount; basic LBS (walking, driving and transit routes, administrative districts)
# 30 CNY per 10,000 in the highest tier; weather 30 CNY per 10,000. Neither page names an API version, so POI 2.0 (v5)
# takes the same price as v3; 30 CNY per 10,000 is the highest per-call price either page lists.
AMAP_PRICE=30_000
# #2565: what an unsettled Gaode attempt holds (see unit_hold): its list price.
AMAP_UNIT_HOLD=AMAP_PRICE
# Only RECEIVED rows whose receipt names one of these exact endpoints and carries a 64-hex
# response_sha256 are priced; every other row keeps its full unit hold. Receipts already in the
# journal are priced when read, so adding an endpoint here changes no stored row.
AMAP_ENDPOINTS={
    'place': frozenset(('https://restapi.amap.com/v3/place/text','https://restapi.amap.com/v3/place/detail',
                        # POI 2.0, written by lio_poi2_tool (observe_poi2) since 2026-11-14.
                        'https://restapi.amap.com/v5/place/text','https://restapi.amap.com/v5/place/around',
                        'https://restapi.amap.com/v5/place/detail',
                        # Administrative districts, written by the Lio city lookup (lio_city.py) since 2026-11-11.
                        'https://restapi.amap.com/v3/config/district')),
    'route': frozenset(('https://restapi.amap.com/v3/direction/walking','https://restapi.amap.com/v3/direction/driving',
                        # Transit routes written by lio_route_tool (observe_route).
                        'https://restapi.amap.com/v3/direction/transit/integrated')),
    'weather': frozenset(('https://restapi.amap.com/v3/weather/weatherInfo',)),
}
# #2565 (JT 2026-12-08 via the coordinator): the shared M4 allowances can be changed in common.env without a release.
# CJ_M4_LIMITS_JSON is a JSON object naming some of these, each an int from 0 to its bound; a name it leaves out keeps
# the code's own value (the module constant beside each use). Read on every check. Malformed (not an object, a
# duplicate or unknown name, a value that is not an int in range): every check that reads it fails closed
# (BudgetUnknown, nothing sent), and Runtime.load refuses to start.
M4_LIMITS_ENV='CJ_M4_LIMITS_JSON'
MAX_M4_CALLS=1_000_000
M4_LIMIT_BOUNDS={
    'transit':MAX_M4_CALLS,'metro_nearby':MAX_M4_CALLS,'nearby':MAX_M4_CALLS,'hotel':MAX_M4_CALLS,
    'roadbook_amap':MAX_M4_CALLS,'model_calls':MAX_M4_CALLS,
    'lio_place':MAX_M4_CALLS,'lio_route':MAX_M4_CALLS,'lio_weather':MAX_M4_CALLS,
    'tool_cny':TOOL_STOP_CNY,'model_cny':MODEL_STOP_CNY,'translation_cny':MODEL_STOP_CNY,
}


def m4_limit_overrides(raw=None):
    """The overrides in CJ_M4_LIMITS_JSON (`raw`, else the environment), or BudgetUnknown."""
    if raw is None:
        raw=os.environ.get(M4_LIMITS_ENV)
        if raw is None:return {}
    try:
        from cj_strict_json import reject_duplicates
        values=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError))
    except (ValueError,RecursionError):
        raise BudgetUnknown('M4 limits configuration invalid') from None
    if (type(values) is not dict or not set(values)<=set(M4_LIMIT_BOUNDS)
            or any(type(value) is not int or not 0<=value<=M4_LIMIT_BOUNDS[name] for name,value in values.items())):
        raise BudgetUnknown('M4 limits configuration invalid')
    return values


def m4_limit(name,default):
    """`name`'s value from CJ_M4_LIMITS_JSON, else `default` (the caller's module constant)."""
    if name not in M4_LIMIT_BOUNDS:raise BudgetUnknown('M4 limits configuration invalid')
    return m4_limit_overrides().get(name,default)


def tool_ceiling():
    """The shared tool cash ceiling, fixed point."""
    return min(TOOL_STOP_CNY,m4_limit('tool_cny',TOOL_TOTAL_CNY))*CNY_SCALE


def model_ceiling():
    """The shared model cash ceiling, fixed point."""
    return min(MODEL_STOP_CNY,m4_limit('model_cny',MODEL_TOTAL_CNY))*CNY_SCALE


def model_call_limit():
    return m4_limit('model_calls',LIMITS['model'][0])


def call_limit(kind):
    """The lifetime count of `kind` (Lio's own Gaode calls: separately counted services excluded)."""
    if kind=='model':return model_call_limit()
    if kind in AMAP_ENDPOINTS:return m4_limit('lio_'+kind,LIMITS[kind][0])
    return LIMITS[kind][0]


def unit_hold(kind):
    """What an unresolved or unpriced attempt of `kind` holds, fixed point.

    #2565: a Gaode kind (place, route, weather: every attempt is one Gaode request) holds AMAP_UNIT_HOLD, the highest
    Gaode per-call list price, instead of the ¥1 unit that let a few hundred unsettled calls close the tool cash.
    Model and fact attempts keep their original unit. Line sublimits (sublimits.py) and the smoke and evidence
    reports keep the original ¥1 unit for every kind: more conservative, and none of them gates the shared tool cash.
    """
    return AMAP_UNIT_HOLD if kind in AMAP_ENDPOINTS else LIMITS[kind][1]*CNY_SCALE


# #2 / PR507 is outside this SQLite ledger: 8 complete Beijing receipts and
# five unresolved original holds. Keep the older 13-hold count cap above.
M1_ESTIMATED=1294*MODEL_INPUT_PRICE+129*MODEL_OUTPUT_PRICE
M1_UNRESOLVED_CNY=MODEL_M1_HOLD_CNY-8
# The original M4 period ends at a fixed boundary; Demo subjects continue to hk_demo.
DEADLINE=boundary('m4_original_period_end')
DEMO_FIRST_END=boundary('hk_demo_first_period_end')  # the first Demo period's fixed end; its ledgers are keyed by it
DEMO_DEADLINE=deadline('hk_demo')
MAC_PRODUCER='codex-mac'
HK_PRODUCER='hk-beta-47.83.147.176'
HK_JOURNAL_ROOT=Path('/home/cj/.local/share/g2c/m4-real-services')
HK_ANCHOR=Path('/control/budget/adoption.json')

# Optional runtime hooks for #3648 global daily LLM cost breaker (unset/None by default).
# RT-28 (#3653): transactional hooks (`tx_reserve`, `tx_settle`, `after_commit`, `on_fault`) run
# inside `adoption.lock` + SQLite `BEGIN IMMEDIATE` so daily USD holds and settlements are atomic.
_MODEL_COST_HOOKS_LOCK=threading.Lock()
_before_model_begin=None
_after_model_finish=None
_tx_reserve_model_budget=None
_tx_settle_model_budget=None
_after_model_budget_commit=None
_on_model_budget_fault=None

_JOURNAL_LOCKS_GUARD=threading.Lock()
_JOURNAL_LOCKS={}


def _journal_thread_lock(path):
    resolved=Path(path).resolve()
    with _JOURNAL_LOCKS_GUARD:
        lock=_JOURNAL_LOCKS.get(resolved)
        if lock is None:
            lock=threading.RLock()
            _JOURNAL_LOCKS[resolved]=lock
        return lock


_DAILY_BUDGET_TABLE_SQL=(
    "CREATE TABLE IF NOT EXISTS daily_budget_entry ("
    "auth_day_key TEXT NOT NULL,"
    "attempt_id TEXT NOT NULL,"
    "state TEXT NOT NULL CHECK(state IN ('HELD','SETTLED','RELEASED')),"
    "held_micro_usd INTEGER NOT NULL CHECK(held_micro_usd >= 0),"
    "settled_micro_usd INTEGER CHECK(settled_micro_usd IS NULL OR settled_micro_usd >= 0),"
    "created_at TEXT NOT NULL,"
    "settled_at TEXT,"
    "PRIMARY KEY (auth_day_key, attempt_id))"
)
_DAILY_BUDGET_ATTEMPT_INDEX_SQL=(
    "CREATE UNIQUE INDEX IF NOT EXISTS daily_budget_entry_attempt_id "
    "ON daily_budget_entry(attempt_id)"
)


def ensure_daily_budget_table(db):
    """Idempotently ensure the transactional daily USD hold/settle ledger table exists in `m4-outflows.sqlite`."""
    db.execute(_DAILY_BUDGET_TABLE_SQL)
    db.execute(_DAILY_BUDGET_ATTEMPT_INDEX_SQL)


def daily_budget_totals(db, auth_day_key):
    """Return `(spent_micro_usd, held_micro_usd, active_count, held_count, settled_count, released_count)`."""
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_budget_entry'"
    ).fetchone() is None:
        return 0, 0, 0, 0, 0, 0
    row=db.execute(
        "SELECT "
        "COALESCE(SUM(CASE WHEN state='SETTLED' THEN settled_micro_usd ELSE 0 END), 0),"
        "COALESCE(SUM(CASE WHEN state='HELD' THEN held_micro_usd ELSE 0 END), 0),"
        "COALESCE(SUM(CASE WHEN state IN ('HELD','SETTLED') THEN 1 ELSE 0 END), 0),"
        "COALESCE(SUM(CASE WHEN state='HELD' THEN 1 ELSE 0 END), 0),"
        "COALESCE(SUM(CASE WHEN state='SETTLED' THEN 1 ELSE 0 END), 0),"
        "COALESCE(SUM(CASE WHEN state='RELEASED' THEN 1 ELSE 0 END), 0) "
        "FROM daily_budget_entry WHERE auth_day_key=?",
        (auth_day_key,),
    ).fetchone()
    return tuple(int(v) for v in row)


def set_model_cost_hooks(*,before_begin=None,after_finish=None,tx_reserve=None,tx_settle=None,after_commit=None,on_fault=None):
    """Register optional worker-level model budget gate, transactional hold/settle hooks, and fault latch."""
    global _before_model_begin,_after_model_finish
    global _tx_reserve_model_budget,_tx_settle_model_budget,_after_model_budget_commit,_on_model_budget_fault
    with _MODEL_COST_HOOKS_LOCK:
        _before_model_begin=before_begin
        _after_model_finish=after_finish
        _tx_reserve_model_budget=tx_reserve
        _tx_settle_model_budget=tx_settle
        _after_model_budget_commit=after_commit
        _on_model_budget_fault=on_fault


def _get_model_cost_hooks():
    with _MODEL_COST_HOOKS_LOCK:
        return (
            _before_model_begin,
            _after_model_finish,
            _tx_reserve_model_budget,
            _tx_settle_model_budget,
            _after_model_budget_commit,
            _on_model_budget_fault,
        )


def check_model_budget():
    """Invoke the optional pre-call model budget gate (no-op when unregistered)."""
    with _MODEL_COST_HOOKS_LOCK:
        hook=_before_model_begin
    if hook is not None:
        hook()


def _notify_model_finished(attempt,raw_receipt):
    with _MODEL_COST_HOOKS_LOCK:
        hook=_after_model_finish
    if hook is not None:
        hook(attempt,raw_receipt)


def _notify_model_budget_fault(exc):
    with _MODEL_COST_HOOKS_LOCK:
        hook=_on_model_budget_fault
    if hook is not None:
        hook(exc)


_RECEIPT_INDEX_NAME='attempt_model_receipt_sha'
_RECEIPT_INDEX_SQL=(
    "CREATE INDEX IF NOT EXISTS attempt_model_receipt_sha "
    "ON attempt(json_extract(receipt, '$.receipt_sha256')) "
    "WHERE kind='model' AND receipt IS NOT NULL"
)
_HEX64_RE=re.compile(r'[0-9a-f]{64}')
# #A05 SRE-08: raise LRU cache capacities from 12,288 to 65,536 to eliminate cache-thrashing cliff.
_ROW_CACHE_MAXSIZE=65_536
_PRICE_CACHE_MAXSIZE=65_536
_MUTATION_STATE=threading.local()
_DEFAULT_MODEL_PRICES=MODEL_PRICES
_DEFAULT_MODEL_INPUT_PRICE=MODEL_INPUT_PRICE
_DEFAULT_MODEL_OUTPUT_PRICE=MODEL_OUTPUT_PRICE
_DEFAULT_AMAP_PRICE=AMAP_PRICE
_DEFAULT_AMAP_ENDPOINTS=AMAP_ENDPOINTS
_SHARED_TOOL_SERVICES_CACHE=None
_MODEL_SERVICE_PRICERS_CACHE=None


def canonical(value):
    return compact(value, sort_keys=True)


@lru_cache(maxsize=_ROW_CACHE_MAXSIZE)
def _encode_attempt_row(attempt_id,kind,input_sha,state,receipt):
    return canonical((attempt_id,kind,input_sha,state,receipt))


def _journal_digest(rows):
    if not rows:
        return 0,hashlib.sha256(b'[]').hexdigest()
    encode=_encode_attempt_row
    parts=[]
    append=parts.append
    for row in rows:
        attempt_id,kind,input_sha,state,receipt=row
        if (type(attempt_id) is str and type(kind) is str and type(input_sha) is str
                and type(state) is str and (receipt is None or type(receipt) is str)):
            append(encode(attempt_id,kind,input_sha,state,receipt))
        else:
            append(canonical(row))
    return len(rows),hashlib.sha256(b'['+b','.join(parts)+b']').hexdigest()


def _read_journal_state(db):
    rows=db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
    count,digest=_journal_digest(rows)
    return rows,count,digest


def journal_state(db):
    _,count,digest=_read_journal_state(db)
    return count,digest


_default_journal_state=journal_state


def _model_service_pricers():
    global _MODEL_SERVICE_PRICERS_CACHE
    if _MODEL_SERVICE_PRICERS_CACHE is None:
        from .menu_budget import menu_price
        from .roadbook_budget import roadbook_price
        from .translation_budget import translation_price
        _MODEL_SERVICE_PRICERS_CACHE={
            'translation.1':translation_price,
            'roadbook.1':roadbook_price,
            'menu.1':menu_price,
        }
    return _MODEL_SERVICE_PRICERS_CACHE


def _cached_shared_tool_services():
    global _SHARED_TOOL_SERVICES_CACHE
    if _SHARED_TOOL_SERVICES_CACHE is None:
        from . import hotel_budget,metro_nearby_budget,nearby_budget,roadbook_budget,transit_budget
        _SHARED_TOOL_SERVICES_CACHE={
            nearby_budget.SERVICE:('place',nearby_budget.ORIGIN,nearby_budget.OPERATIONS,True),
            metro_nearby_budget.SERVICE:('place',metro_nearby_budget.ORIGIN,metro_nearby_budget.OPERATIONS,True),
            hotel_budget.SERVICE:('place',hotel_budget.ORIGIN,hotel_budget.OPERATIONS,True),
            roadbook_budget.AMAP_SERVICE:('place',roadbook_budget.AMAP_ORIGIN,roadbook_budget.AMAP_OPERATIONS,True),
            transit_budget.SERVICE:(transit_budget.KIND,transit_budget.ORIGIN,transit_budget.OPERATIONS,True),
        }
    return _SHARED_TOOL_SERVICES_CACHE


def _price_receipt_uncached(kind, raw, services=None):
    if raw is None:
        return None
    try:
        receipt=json.loads(raw)
    except (ValueError,TypeError):
        return None
    if type(receipt) is not dict:
        return None
    digest=receipt.get('receipt_sha256' if kind=='model' else 'response_sha256')
    if type(digest) is not str or _HEX64_RE.fullmatch(digest) is None:
        return None
    if kind=='model':
        service=receipt.get('service')
        if type(service) is str:
            pricer=_model_service_pricers().get(service)
            if pricer is not None:
                return pricer(receipt)
        supplier=(receipt.get('model_id'),receipt.get('region'),receipt.get('endpoint'))
        prices=(MODEL_PRICES.get(supplier)
                if (type(supplier[0]) is str and type(supplier[1]) is str and type(supplier[2]) is str)
                else None)
        if prices is None:
            return None
        usage=receipt.get('usage')
        if type(usage) is not dict:
            return None
        prompt=usage.get('prompt_tokens')
        completion=usage.get('completion_tokens')
        total=usage.get('total_tokens')
        if (type(prompt) is not int or type(completion) is not int or type(total) is not int
                or not (0<=prompt<=1_000_000 and 0<=completion<=1_000_000 and 0<total<=1_000_000)
                or total!=prompt+completion):
            return None
        return prompt*prices[0]+completion*prices[1]
    endpoint=receipt.get('endpoint')
    if services is None:
        services=(_cached_shared_tool_services() if shared_tool_services is _default_shared_tool_services
                  else shared_tool_services())
    service=receipt.get('service')
    if type(service) is str and service in services:
        # Only on a row of the registered kind; a mismatched kind never falls back to AMAP_ENDPOINTS.
        registered,origin,operations,_=services[service]
        operation=receipt.get('operation')
        if (registered==kind and type(operation) is str and operation in operations
                and endpoint==origin+operations[operation]):
            return AMAP_PRICE
        return None
    endpoints=AMAP_ENDPOINTS.get(kind)
    if endpoints is not None and type(endpoint) is str and endpoint in endpoints:
        return AMAP_PRICE
    return None


@lru_cache(maxsize=_PRICE_CACHE_MAXSIZE)
def _price_receipt_cached(kind, raw):
    return _price_receipt_uncached(kind, raw, _cached_shared_tool_services())


def _default_pricing_active():
    return (MODEL_PRICES is _DEFAULT_MODEL_PRICES
            and MODEL_INPUT_PRICE==_DEFAULT_MODEL_INPUT_PRICE
            and MODEL_OUTPUT_PRICE==_DEFAULT_MODEL_OUTPUT_PRICE
            and AMAP_PRICE==_DEFAULT_AMAP_PRICE
            and AMAP_ENDPOINTS is _DEFAULT_AMAP_ENDPOINTS
            and shared_tool_services is _default_shared_tool_services
            and _price_receipt is _default_price_receipt)


def _price_receipt(kind, raw):
    if raw is None:
        return None
    if type(kind) is str and type(raw) is str and _default_pricing_active():
        return _price_receipt_cached(kind, raw)
    return _price_receipt_uncached(kind, raw)


_default_price_receipt=_price_receipt


def shared_tool_services():
    """Gaode services authorized apart from the Lio pipeline that share the tool cash ceiling.

    service -> (kind, origin, operations, counted separately from entry 3's allowance of that kind).
    Nearby (entry 12 item 1), hotel search (item 3, revised in #1534), metro station surroundings (item 5,
    #1577) and roadbook places (entry 18) are place calls; intercity trains (item 4, #1520) are route calls.
    Each has its own count.
    """
    return dict(_cached_shared_tool_services())


_default_shared_tool_services=shared_tool_services


def _has_receipt_index(db):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?",
        (_RECEIPT_INDEX_NAME,),
    ).fetchone() is not None


def _ensure_receipt_index(db):
    if not _has_receipt_index(db):
        db.execute(_RECEIPT_INDEX_SQL)


def _active_mutation_snapshot(db):
    stack=getattr(_MUTATION_STATE,'stack',None)
    if not stack:
        return None,None
    entry_db,entry_changes,rows,has_sublimits=stack[-1]
    if entry_db is db and entry_changes is not None and getattr(db,'total_changes',None)==entry_changes:
        return rows,has_sublimits
    return None,None


def shared_place_services():
    """The place services of `shared_tool_services`, in the original (origin, operations, separate) shape."""
    return {service:(origin,operations,separate)
            for service,(kind,origin,operations,separate) in shared_tool_services().items() if kind=='place'}


def separately_counted(db,kind):
    """Attempts of `kind` that belong to a separately counted service, not the legacy allowance."""
    return sum(db.execute("SELECT count(*) FROM attempt WHERE kind=? AND id GLOB ?",(kind,service+':*')).fetchone()[0]
               for service,(registered,_,_,separate) in shared_tool_services().items() if separate and registered==kind)


def separately_counted_place(db):
    """Place attempts that belong to a separately counted service, not the legacy allowance."""
    return separately_counted(db,'place')


def authorization_usage(db=None, *, rows=None):
    """Read-only totals over original rows, in fixed-point CNY for each category.

    Accepts either `db` (backward-compatible default) or pre-fetched `rows`
    (`(id, kind, input_sha, state, receipt)` or `(kind, state, receipt)` tuples)
    to avoid a second full scan of `attempt` inside `mutation()`.
    """
    counts=dict.fromkeys(LIMITS,0)
    estimates=dict.fromkeys(LIMITS,0)
    holds=dict.fromkeys(LIMITS,0)
    if rows is None:
        if db is None:
            raise TypeError('authorization_usage requires db or rows')
        rows,_=_active_mutation_snapshot(db)
    unit_holds={kind:unit_hold(kind) for kind in LIMITS}
    use_cache=_default_pricing_active()
    price_cached=_price_receipt_cached
    price_fn=_price_receipt
    default_price=_price_receipt is _default_price_receipt
    services=None
    if not use_cache and default_price:
        services=(_cached_shared_tool_services() if shared_tool_services is _default_shared_tool_services
                  else shared_tool_services())
    source=db.execute('SELECT kind,state,receipt FROM attempt') if rows is None else rows
    for row in source:
        if len(row)==5:
            _,kind,_,state,receipt=row
        else:
            kind,state,receipt=row
        counts[kind]+=1
        if state=='RECEIVED' and receipt is not None:
            if use_cache and type(kind) is str and type(receipt) is str:
                estimate=price_cached(kind,receipt)
            elif default_price:
                estimate=_price_receipt_uncached(kind,receipt,services)
            else:
                estimate=price_fn(kind,receipt)
        else:
            estimate=None
        if estimate is None:
            holds[kind]+=unit_holds[kind]
        else:
            estimates[kind]+=estimate
    estimates['model']+=M1_ESTIMATED
    holds['model']+=M1_UNRESOLVED_CNY*CNY_SCALE
    return counts,estimates,holds


def save_anchor(value):
    temporary=HK_ANCHOR.with_suffix('.tmp')
    with temporary.open('x') as output:
        os.chmod(temporary,0o600);json.dump(value,output);output.flush();os.fsync(output.fileno())
    temporary.replace(HK_ANCHOR)
    descriptor=os.open(HK_ANCHOR.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)


class AuthorizationBudget:
    def __init__(self,root,*,clock=lambda:datetime.now(ZoneInfo('Asia/Shanghai')),authorization_guard=None,demo=False):
        self.root=Path(root);self.clock=clock;self.authorization_guard=authorization_guard
        self.producer=os.environ.get('CJ_M4_BUDGET_PRODUCER',MAC_PRODUCER)
        if demo and (self.producer!=HK_PRODUCER or authorization_guard is None):
            raise BudgetUnknown('explicit HK Demo authorization guard required')
        self.deadline=DEMO_DEADLINE if demo else DEADLINE
        if self.producer not in (MAC_PRODUCER,HK_PRODUCER):raise BudgetUnknown('explicit M4 producer required')
        if self.producer==HK_PRODUCER and (self.root!=HK_JOURNAL_ROOT or not (self.root/'m4-outflows.sqlite').is_file() or not HK_ANCHOR.is_file()):
            raise BudgetUnknown('existing_unique_HK_journal_and_control_required')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/'m4-outflows.sqlite'
        with self.connect() as db:
            if self.producer==MAC_PRODUCER:
                db.execute('CREATE TABLE IF NOT EXISTS attempt(id TEXT PRIMARY KEY,kind TEXT NOT NULL,input_sha TEXT NOT NULL,state TEXT NOT NULL,receipt TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS producer(singleton INTEGER PRIMARY KEY CHECK(singleton=1),identity TEXT NOT NULL,ledger_id TEXT NOT NULL)')
                db.execute('INSERT OR IGNORE INTO producer VALUES(1,?,?)',(MAC_PRODUCER,uuid.uuid4().hex))
                if (not (self.root/'transfer.json').exists()
                        and db.execute('SELECT identity FROM producer WHERE singleton=1').fetchone()==(MAC_PRODUCER,)):
                    _ensure_receipt_index(db)
            self.ledger_id=db.execute('SELECT ledger_id FROM producer WHERE singleton=1').fetchone()[0]
            needs_hk_index=False
            if self.producer==HK_PRODUCER:
                self.require_producer(db)
                needs_hk_index=not _has_receipt_index(db)
        if needs_hk_index:
            with (HK_ANCHOR.parent/'adoption.lock').open('a') as handle:
                fcntl.flock(handle,fcntl.LOCK_EX)
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    self.require_producer(db)
                    _ensure_receipt_index(db)
        self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        connection=sqlite3.connect(self.path.resolve().as_uri()+('?mode=rw' if self.producer==HK_PRODUCER else '?mode=rwc'),uri=True,timeout=10)
        connection.execute('PRAGMA synchronous=FULL')
        try:
            with connection:yield connection
        finally:connection.close()

    def check_date(self):
        now=self.clock()
        if now.tzinfo is None or now>=self.deadline:raise BudgetUnknown('M4 authorization expired')
        if self.authorization_guard is not None:self.authorization_guard()

    def _require_producer_snapshot(self,db):
        if db.execute('SELECT identity,ledger_id FROM producer WHERE singleton=1').fetchone()!=(self.producer,self.ledger_id):
            raise BudgetUnknown('M4 journal moved; original producer is read only')
        if self.producer==MAC_PRODUCER and (self.root/'transfer.json').exists():
            raise BudgetUnknown('M4 original Mac transfer is read only')
        if self.producer==HK_PRODUCER:
            from .sublimits import ADOPTED,snapshot
            anchor=json.loads(HK_ANCHOR.read_bytes())
            if journal_state is _default_journal_state:
                rows,count,digest=_read_journal_state(db)
            else:
                rows=None
                count,digest=journal_state(db)
            if (anchor['state'] not in ('ADOPTED',ADOPTED) or anchor['ledger_id']!=self.ledger_id
                    or (count,digest)!=(anchor['attempt_count'],anchor['attempts_sha256'])):
                raise BudgetUnknown('M4 non-restored adoption control differs')
            allocations=snapshot(db)
            if ((anchor['state']==ADOPTED)!=(allocations is not None) or
                    allocations is not None and anchor.get('sublimits_sha256')!=allocations):
                raise BudgetUnknown('M4 non-restored sublimit control differs')
            return anchor,rows,allocations is not None
        return None,None,None

    def require_producer(self,db):
        anchor,_,_=self._require_producer_snapshot(db)
        return anchor

    @contextmanager
    def mutation(self,*,on_committed=None):
        # Commit a non-restored write intent before SQLite can commit. A crash
        # between stores is HOLD, never permission to replay an original send.
        thread_lock=_journal_thread_lock(self.path)
        with thread_lock:
            lock=(HK_ANCHOR.parent/'adoption.lock').open('a') if self.producer==HK_PRODUCER else nullcontext()
            with lock as handle:
                if self.producer==HK_PRODUCER:fcntl.flock(handle,fcntl.LOCK_EX)
                intent=None
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    if (type(self).require_producer is AuthorizationBudget.require_producer
                            and 'require_producer' not in self.__dict__):
                        anchor,rows,has_sublimits=self._require_producer_snapshot(db)
                    else:
                        anchor=self.require_producer(db)
                        rows=None;has_sublimits=None
                    stack=getattr(_MUTATION_STATE,'stack',None)
                    if stack is None:
                        stack=[];_MUTATION_STATE.stack=stack
                    stack.append((db,getattr(db,'total_changes',None),rows,has_sublimits))
                    try:
                        yield db
                    finally:
                        stack.pop()
                    if self.producer==HK_PRODUCER:
                        from .sublimits import snapshot
                        count,digest=journal_state(db)
                        intent=dict(anchor,state='WRITE_INTENT',attempt_count=count,attempts_sha256=digest)
                        allocations=snapshot(db)
                        if allocations is not None:intent['sublimits_sha256']=allocations
                        save_anchor(intent)
                if intent is not None:
                    from .sublimits import ADOPTED
                    save_anchor(dict(intent,state=ADOPTED if 'sublimits_sha256' in intent else 'ADOPTED'))
                # Execute post-commit snapshot export WHILE STILL HOLDING thread_lock & adoption.lock
                # so concurrent begin()/finish() calls can never interleave or overwrite newer totals (RT-28 P1-1).
                if on_committed is not None:
                    on_committed()

    def begin(self,attempt,kind,raw,*,estimated_micro_usd=None):
        self.check_date()
        if kind not in LIMITS or type(attempt) is not str or not 1<=len(attempt)<=128:
            raise BudgetUnknown('M4 original attempt unavailable')
        if estimated_micro_usd is not None and (type(estimated_micro_usd) is not int or estimated_micro_usd<0):
            raise BudgetUnknown('M4 daily budget estimate invalid')
        before_begin,_,tx_reserve,_,after_commit,_=_get_model_cost_hooks()
        if kind=='model' and before_begin is not None:
            before_begin()
        reserved_snapshot=[]
        def _export_reserved():
            if reserved_snapshot and after_commit is not None:
                after_commit(reserved_snapshot[0],phase='reserve')
        try:
            with self.mutation(on_committed=_export_reserved if kind=='model' and after_commit is not None else None) as db:
                if db.execute('SELECT 1 FROM attempt WHERE id=?',(attempt,)).fetchone():
                    raise BudgetUnknown('M4 original attempt is read only')
                rows,has_sublimits=_active_mutation_snapshot(db)
                counts,estimates,holds=authorization_usage(db,rows=rows)
                count=counts[kind]
                if kind in ('place','route'):
                    # Separately authorized services (Nearby, hotel search, intercity trains)
                    # share cash, not the legacy Lio place or route allowance.
                    count-=separately_counted(db,kind)
                if count>=call_limit(kind):
                    raise BudgetUnknown('M4 call allowance exhausted')
                reserve=unit_hold(kind)
                if kind=='model':
                    if estimates[kind]+holds[kind]+reserve>model_ceiling():
                        raise BudgetUnknown('M4 model authorization ceiling')
                elif sum(estimates[k]+holds[k] for k in LIMITS if k!='model')+reserve>tool_ceiling():
                    raise BudgetUnknown('M4 tool authorization ceiling')
                from .sublimits import admit,is_active
                if has_sublimits is None:
                    has_sublimits=is_active(db)
                line=admit(db,attempt,kind) if has_sublimits else None
                if kind=='model' and tx_reserve is not None:
                    snap=tx_reserve(db,attempt,estimated_micro_usd)
                    if snap is not None:
                        reserved_snapshot.append(snap)
                db.execute('INSERT INTO attempt VALUES(?,?,?,\'INTENT\',NULL)',
                           (attempt,kind,hashlib.sha256(raw).hexdigest()))
                if line is not None:db.execute('INSERT INTO attempt_sublimit VALUES(?,?)',(attempt,line))
        except BudgetUnknown:
            raise
        except (sqlite3.Error,OSError) as exc:
            if kind=='model':
                _notify_model_budget_fault(exc)
            if isinstance(exc,sqlite3.Error):
                raise BudgetUnknown('M4 authorization storage unavailable') from None
            raise

    def finish(self,attempt,receipt):
        # The producer supplies bounded metadata only; keys/body/text never enter.
        raw_receipt=canonical(receipt).decode()
        is_model=False
        settled_snapshot=[]
        _,after_finish,_,tx_settle,after_commit,_=_get_model_cost_hooks()
        def _export_settled():
            if settled_snapshot and after_commit is not None:
                after_commit(settled_snapshot[0],phase='settle')
        try:
            with self.mutation(on_committed=_export_settled if after_commit is not None else None) as db:
                if 'receipt_sha256' in receipt and db.execute(
                        "SELECT 1 FROM attempt WHERE id<>? AND kind='model' AND receipt IS NOT NULL AND json_extract(receipt,'$.receipt_sha256')=?",
                        (attempt,receipt['receipt_sha256']),
                ).fetchone():
                    raise BudgetUnknown('M4 supplier receipt identity reused; original outcome unknown')
                row=db.execute('SELECT kind FROM attempt WHERE id=? AND state=\'INTENT\'',(attempt,)).fetchone()
                if row is None:
                    raise BudgetUnknown('M4 original receipt unavailable')
                is_model=row[0]=='model'
                if db.execute('UPDATE attempt SET state=\'RECEIVED\',receipt=? WHERE id=? AND state=\'INTENT\'',
                              (raw_receipt,attempt)).rowcount!=1:
                    raise BudgetUnknown('M4 original receipt unavailable')
                if is_model and tx_settle is not None:
                    snap=tx_settle(db,attempt,raw_receipt)
                    if snap is not None:
                        settled_snapshot.append(snap)
        except BudgetUnknown:
            raise
        except (sqlite3.Error,OSError) as exc:
            _notify_model_budget_fault(exc)
            if isinstance(exc,sqlite3.Error):
                raise BudgetUnknown('M4 authorization storage unavailable') from None
            raise
        if is_model and tx_settle is None and after_finish is not None:
            after_finish(attempt,raw_receipt)

    def daily_budget_state(self,auth_day_key):
        """Read-only summary of transactional daily USD entries for `auth_day_key`."""
        with self.connect() as db:
            spent,held,active_count,held_count,settled_count,released_count=daily_budget_totals(db,auth_day_key)
        return dict(
            auth_day_key=auth_day_key,
            spent_micro_usd=spent,
            held_micro_usd=held,
            request_count=active_count,
            held_count=held_count,
            settled_count=settled_count,
            released_count=released_count,
        )

    def release_daily_budget_hold(self,auth_day_key,attempt_id,*,released_at=None):
        """Idempotently release an unresolved HELD entry keyed by `(auth_day_key, attempt_id)`.

        Never modifies a SETTLED entry or a different `auth_day_key`. Returns True iff a HELD row transitioned.
        """
        if type(auth_day_key) is not str or not auth_day_key or type(attempt_id) is not str or not attempt_id:
            raise BudgetUnknown('M4 daily budget key invalid')
        stamp=released_at if type(released_at) is str and released_at else self.clock().isoformat()
        released=False
        snapshot_info=[]
        _,_,_,_,after_commit,_=_get_model_cost_hooks()
        def _export_released():
            if snapshot_info and after_commit is not None:
                after_commit(snapshot_info[0],phase='release')
        try:
            with self.mutation(on_committed=_export_released if after_commit is not None else None) as db:
                ensure_daily_budget_table(db)
                cur=db.execute(
                    "UPDATE daily_budget_entry SET state='RELEASED',settled_at=? "
                    "WHERE auth_day_key=? AND attempt_id=? AND state='HELD'",
                    (stamp,auth_day_key,attempt_id),
                )
                released=cur.rowcount==1
                if released:
                    spent,held,active_count,_,_,_=daily_budget_totals(db,auth_day_key)
                    snapshot_info.append((auth_day_key,spent,held,active_count))
        except BudgetUnknown:
            raise
        except (sqlite3.Error,OSError) as exc:
            _notify_model_budget_fault(exc)
            if isinstance(exc,sqlite3.Error):
                raise BudgetUnknown('M4 authorization storage unavailable') from None
            raise
        return released

    def settle_daily_budget_hold(self,auth_day_key,attempt_id,actual_micro_usd,*,settled_at=None):
        """Idempotently settle a HELD entry keyed by `(auth_day_key, attempt_id)`.

        Returns True iff a HELD row transitioned to SETTLED (repeat calls are no-ops returning False).
        """
        if (type(auth_day_key) is not str or not auth_day_key
                or type(attempt_id) is not str or not attempt_id
                or type(actual_micro_usd) is not int or actual_micro_usd<0):
            raise BudgetUnknown('M4 daily budget settlement invalid')
        stamp=settled_at if type(settled_at) is str and settled_at else self.clock().isoformat()
        settled=False
        snapshot_info=[]
        _,_,_,_,after_commit,_=_get_model_cost_hooks()
        def _export_settled():
            if snapshot_info and after_commit is not None:
                after_commit(snapshot_info[0],phase='settle')
        try:
            with self.mutation(on_committed=_export_settled if after_commit is not None else None) as db:
                ensure_daily_budget_table(db)
                cur=db.execute(
                    "UPDATE daily_budget_entry SET state='SETTLED',settled_micro_usd=?,settled_at=? "
                    "WHERE auth_day_key=? AND attempt_id=? AND state='HELD'",
                    (actual_micro_usd,stamp,auth_day_key,attempt_id),
                )
                settled=cur.rowcount==1
                if settled:
                    spent,held,active_count,_,_,_=daily_budget_totals(db,auth_day_key)
                    snapshot_info.append((auth_day_key,spent,held,active_count))
        except BudgetUnknown:
            raise
        except (sqlite3.Error,OSError) as exc:
            _notify_model_budget_fault(exc)
            if isinstance(exc,sqlite3.Error):
                raise BudgetUnknown('M4 authorization storage unavailable') from None
            raise
        return settled

    def inspect(self):
        with self.connect() as db:
            rows=db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY rowid').fetchall()
        return [dict(attempt_id=a,kind=k,input_sha=s,state=t,receipt=None if r is None else json.loads(r)) for a,k,s,t,r in rows]
