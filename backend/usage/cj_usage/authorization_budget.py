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
import uuid
from zoneinfo import ZoneInfo

from .authorization_deadlines import boundary,deadline
from .metered_exit import BudgetUnknown

# JT 2026-11-07, #495/6708986558. Keep the previous count limits and unit holds.
MODEL_STOP_CNY=10000
MODEL_TOTAL_CNY=10000
MODEL_M1_HOLD_CNY=13
LIMITS={'model':(min(MODEL_STOP_CNY,MODEL_TOTAL_CNY)-MODEL_M1_HOLD_CNY,1),
        'place':(1200,1),'route':(600,1),'weather':(200,1),'fact':(240,0)}
TOOL_STOP_CNY=10000
TOOL_TOTAL_CNY=500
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
            holds[kind]+=LIMITS[kind][1]*CNY_SCALE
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
        with self.mutation() as db:
            if db.execute('SELECT 1 FROM attempt WHERE id=?',(attempt,)).fetchone():
                raise BudgetUnknown('M4 original attempt is read only')
            counts,estimates,holds=authorization_usage(db)
            count=counts[kind]
            if kind in ('place','route'):
                # Separately authorized services (Nearby, hotel search, intercity trains)
                # share cash, not the legacy Lio place or route allowance.
                count-=separately_counted(db,kind)
            if count>=LIMITS[kind][0]:raise BudgetUnknown('M4 call allowance exhausted')
            reserve=LIMITS[kind][1]*CNY_SCALE
            if kind=='model':
                if estimates[kind]+holds[kind]+reserve>min(MODEL_STOP_CNY,MODEL_TOTAL_CNY)*CNY_SCALE:
                    raise BudgetUnknown('M4 model authorization ceiling')
            elif sum(estimates[k]+holds[k] for k in LIMITS if k!='model')+reserve>min(TOOL_STOP_CNY,TOOL_TOTAL_CNY)*CNY_SCALE:
                raise BudgetUnknown('M4 tool authorization ceiling')
            from .sublimits import snapshot,admit
            line=admit(db,attempt,kind) if snapshot(db) is not None else None
            db.execute('INSERT INTO attempt VALUES(?,?,?,\'INTENT\',NULL)',
                       (attempt,kind,hashlib.sha256(raw).hexdigest()))
            if line is not None:db.execute('INSERT INTO attempt_sublimit VALUES(?,?)',(attempt,line))

    def finish(self,attempt,receipt):
        # The producer supplies bounded metadata only; keys/body/text never enter.
        with self.mutation() as db:
            if 'receipt_sha256' in receipt and db.execute("SELECT 1 FROM attempt WHERE id<>? AND kind='model' AND json_extract(receipt,'$.receipt_sha256')=?",(attempt,receipt['receipt_sha256'])).fetchone():
                raise BudgetUnknown('M4 supplier receipt identity reused; original outcome unknown')
            if db.execute('UPDATE attempt SET state=\'RECEIVED\',receipt=? WHERE id=? AND state=\'INTENT\'',
                          (canonical(receipt).decode(),attempt)).rowcount!=1:
                raise BudgetUnknown('M4 original receipt unavailable')

    def inspect(self):
        with self.connect() as db:
            rows=db.execute('SELECT id,kind,input_sha,state,receipt FROM attempt ORDER BY rowid').fetchall()
        return [dict(attempt_id=a,kind=k,input_sha=s,state=t,receipt=None if r is None else json.loads(r)) for a,k,s,t,r in rows]
