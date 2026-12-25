"""M4 authorization ceiling, in addition to (never instead of) the RUN Meter.

One durable intent per original Meter attempt; no retry or financial settlement.
Complete, priceable receipts use public list prices. Unresolved attempts retain
their original hold, and a new attempt must fit its full hold before dispatch.
The operator keeps this journal across releases/restores, outside database dumps.
"""
from cj_strict_json import compact
from contextlib import contextmanager,nullcontext
from datetime import datetime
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
# deepseek-flash (JT 2026-12-03, #2299): peak list price read 2026-12-03 from
# https://api-docs.deepseek.com/zh-cn/quick_start/pricing, input (cache miss) 2 and output 8 CNY per
# million tokens. Off-peak is half and a cache hit is 0.04; like DashScope, cache and off-peak
# discounts are not inferred. The page bills total input and output tokens and does not say whether
# thinking tokens sit inside completion_tokens; the receipt keeps reasoning_tokens for that check.
MODEL_PRICES={
    ('qwen3.8-flash','cn-beijing','https://dashscope.aliyuncs.com/compatible-mode/v1'):(MODEL_INPUT_PRICE,MODEL_OUTPUT_PRICE),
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
_MODEL_COST_HOOKS_LOCK=threading.Lock()
_before_model_begin=None
_after_model_finish=None


def set_model_cost_hooks(*,before_begin=None,after_finish=None):
    """Register optional worker-level model budget gate and post-finish cost observer."""
    global _before_model_begin,_after_model_finish
    with _MODEL_COST_HOOKS_LOCK:
        _before_model_begin=before_begin
        _after_model_finish=after_finish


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


def canonical(value):
    return compact(value, sort_keys=True)


def journal_state(db):
    rows=db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY id').fetchall()
    return len(rows),hashlib.sha256(canonical(rows)).hexdigest()


def _price_receipt(kind, raw):
    if raw is None:
        return None
    try:
        receipt=json.loads(raw)
    except (ValueError,TypeError):
        return None
    if type(receipt) is not dict:
        return None
    digest=receipt.get('receipt_sha256' if kind=='model' else 'response_sha256')
    if type(digest) is not str or re.fullmatch('[0-9a-f]{64}',digest) is None:
        return None
    if kind=='model':
        if receipt.get('service') == 'translation.1':
            from .translation_budget import translation_price
            return translation_price(receipt)
        if receipt.get('service') == 'roadbook.1':
            from .roadbook_budget import roadbook_price
            return roadbook_price(receipt)
        if receipt.get('service') == 'menu.1':
            from .menu_budget import menu_price
            return menu_price(receipt)
        supplier=(receipt.get('model_id'),receipt.get('region'),receipt.get('endpoint'))
        prices=MODEL_PRICES.get(supplier) if all(type(value) is str for value in supplier) else None
        if prices is None:
            return None
        usage=receipt.get('usage')
        if type(usage) is not dict:
            return None
        prompt,completion,total=(usage.get(key) for key in ('prompt_tokens','completion_tokens','total_tokens'))
        if (any(type(value) is not int or not 0<=value<=1_000_000 for value in (prompt,completion,total))
                or not 0<total==prompt+completion):
            return None
        return prompt*prices[0]+completion*prices[1]
    endpoint=receipt.get('endpoint')
    services=shared_tool_services()
    if receipt.get('service') in services:
        # Only on a row of the registered kind; a mismatched kind never falls back to AMAP_ENDPOINTS.
        registered,origin,operations,_=services[receipt.get('service')]
        operation=receipt.get('operation')
        if (registered==kind and type(operation) is str and operation in operations
                and endpoint==origin+operations[operation]):
            return AMAP_PRICE
        return None
    if kind in AMAP_ENDPOINTS and type(endpoint) is str and endpoint in AMAP_ENDPOINTS[kind]:
        return AMAP_PRICE
    return None


def shared_tool_services():
    """Gaode services authorized apart from the Lio pipeline that share the tool cash ceiling.

    service -> (kind, origin, operations, counted separately from entry 3's allowance of that kind).
    Nearby (entry 12 item 1), hotel search (item 3, revised in #1534), metro station surroundings (item 5,
    #1577) and roadbook places (entry 18) are place calls; intercity trains (item 4, #1520) are route calls.
    Each has its own count.
    """
    from . import hotel_budget,metro_nearby_budget,nearby_budget,roadbook_budget,transit_budget
    return {nearby_budget.SERVICE:('place',nearby_budget.ORIGIN,nearby_budget.OPERATIONS,True),
            metro_nearby_budget.SERVICE:('place',metro_nearby_budget.ORIGIN,metro_nearby_budget.OPERATIONS,True),
            hotel_budget.SERVICE:('place',hotel_budget.ORIGIN,hotel_budget.OPERATIONS,True),
            roadbook_budget.AMAP_SERVICE:('place',roadbook_budget.AMAP_ORIGIN,roadbook_budget.AMAP_OPERATIONS,True),
            transit_budget.SERVICE:(transit_budget.KIND,transit_budget.ORIGIN,transit_budget.OPERATIONS,True)}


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


def authorization_usage(db):
    """Read-only totals over original rows, in fixed-point CNY for each category."""
    counts=dict.fromkeys(LIMITS,0)
    estimates=dict.fromkeys(LIMITS,0)
    holds=dict.fromkeys(LIMITS,0)
    for kind,state,receipt in db.execute('SELECT kind,state,receipt FROM attempt'):
        counts[kind]+=1
        estimate=_price_receipt(kind,receipt) if state=='RECEIVED' else None
        if estimate is None:
            holds[kind]+=unit_hold(kind)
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
            self.ledger_id=db.execute('SELECT ledger_id FROM producer WHERE singleton=1').fetchone()[0]
            if self.producer==HK_PRODUCER:self.require_producer(db)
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

    def require_producer(self,db):
        if db.execute('SELECT identity,ledger_id FROM producer WHERE singleton=1').fetchone()!=(self.producer,self.ledger_id):
            raise BudgetUnknown('M4 journal moved; original producer is read only')
        if self.producer==MAC_PRODUCER and (self.root/'transfer.json').exists():
            raise BudgetUnknown('M4 original Mac transfer is read only')
        if self.producer==HK_PRODUCER:
            from .sublimits import ADOPTED,snapshot
            anchor=json.loads(HK_ANCHOR.read_bytes())
            if (anchor['state'] not in ('ADOPTED',ADOPTED) or anchor['ledger_id']!=self.ledger_id
                    or journal_state(db)!=(anchor['attempt_count'],anchor['attempts_sha256'])):
                raise BudgetUnknown('M4 non-restored adoption control differs')
            allocations=snapshot(db)
            if ((anchor['state']==ADOPTED)!=(allocations is not None) or
                    allocations is not None and anchor.get('sublimits_sha256')!=allocations):
                raise BudgetUnknown('M4 non-restored sublimit control differs')
            return anchor

    @contextmanager
    def mutation(self):
        # Commit a non-restored write intent before SQLite can commit. A crash
        # between stores is HOLD, never permission to replay an original send.
        lock=(HK_ANCHOR.parent/'adoption.lock').open('a') if self.producer==HK_PRODUCER else nullcontext()
        with lock as handle:
            if self.producer==HK_PRODUCER:fcntl.flock(handle,fcntl.LOCK_EX)
            intent=None
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                anchor=self.require_producer(db)
                yield db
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

    def begin(self,attempt,kind,raw):
        self.check_date()
        if kind not in LIMITS or type(attempt) is not str or not 1<=len(attempt)<=128:
            raise BudgetUnknown('M4 original attempt unavailable')
        if kind=='model':
            check_model_budget()
        with self.mutation() as db:
            if db.execute('SELECT 1 FROM attempt WHERE id=?',(attempt,)).fetchone():
                raise BudgetUnknown('M4 original attempt is read only')
            counts,estimates,holds=authorization_usage(db)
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
            from .sublimits import snapshot,admit
            line=admit(db,attempt,kind) if snapshot(db) is not None else None
            db.execute('INSERT INTO attempt VALUES(?,?,?,\'INTENT\',NULL)',
                       (attempt,kind,hashlib.sha256(raw).hexdigest()))
            if line is not None:db.execute('INSERT INTO attempt_sublimit VALUES(?,?)',(attempt,line))

    def finish(self,attempt,receipt):
        # The producer supplies bounded metadata only; keys/body/text never enter.
        raw_receipt=canonical(receipt).decode()
        is_model=False
        with self.mutation() as db:
            if 'receipt_sha256' in receipt and db.execute("SELECT 1 FROM attempt WHERE id<>? AND kind='model' AND json_extract(receipt,'$.receipt_sha256')=?",(attempt,receipt['receipt_sha256'])).fetchone():
                raise BudgetUnknown('M4 supplier receipt identity reused; original outcome unknown')
            row=db.execute('SELECT kind FROM attempt WHERE id=? AND state=\'INTENT\'',(attempt,)).fetchone()
            if row is None:
                raise BudgetUnknown('M4 original receipt unavailable')
            is_model=row[0]=='model'
            if db.execute('UPDATE attempt SET state=\'RECEIVED\',receipt=? WHERE id=? AND state=\'INTENT\'',
                          (raw_receipt,attempt)).rowcount!=1:
                raise BudgetUnknown('M4 original receipt unavailable')
        if is_model:
            _notify_model_finished(attempt,raw_receipt)

    def inspect(self):
        with self.connect() as db:
            rows=db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY rowid').fetchall()
        return [dict(attempt_id=a,kind=k,input_sha=s,state=t,receipt=None if r is None else json.loads(r)) for a,k,s,t,r in rows]
