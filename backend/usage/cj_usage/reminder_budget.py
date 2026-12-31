"""Metadata-only attempts for the model-written closing advice of trip reminder cards (A-7 #2851), in the original HK
authorization journal.

One row per supplier call, `reminder.1:<Beijing day>:<key>`, written as INTENT under the ledger lock before the request
is sent and settled with the supplier's usage. The call counts against the shared M4 model call count and stop line like
every model call, against DAILY_CALLS of its own and against SUBLIMIT, where an unsettled call counts its full hold.
The row holds no card text, trip or account.
"""
import hashlib
import os
import re
from zoneinfo import ZoneInfo

from .authorization_budget import (
    CNY_SCALE, DASHSCOPE_BEIJING_ENDPOINT, DASHSCOPE_SINGAPORE_ENDPOINT, LIMITS,
    MODEL_STOP_CNY, MODEL_TOTAL_CNY, _price_receipt, authorization_usage, canonical, check_model_budget, m4_limit,
)
from .metered_exit import BudgetUnknown

SERVICE = 'reminder.1'
DAILY_CALLS = 200
SUBLIMIT = 30 * CNY_SCALE
MODEL = 'qwen3.8-flash'
DEFAULT_REGION = 'cn-beijing'
REGION_ENDPOINTS = {
    'cn-beijing': DASHSCOPE_BEIJING_ENDPOINT,
    'ap-southeast-1': DASHSCOPE_SINGAPORE_ENDPOINT,
}
REGION = DEFAULT_REGION
ENDPOINT = REGION_ENDPOINTS[DEFAULT_REGION]
BEIJING = ZoneInfo('Asia/Shanghai')


def resolve_region(region=None, *, environ=None):
    """Resolve and strictly validate the DashScope region (fail-closed on unknown values)."""
    if region is None:
        source = os.environ if environ is None else environ
        raw = source.get('CJ_DASHSCOPE_REGION')
        if raw is None:
            return DEFAULT_REGION
        region = raw
    if type(region) is not str or region not in REGION_ENDPOINTS:
        raise ValueError('unsupported CJ_DASHSCOPE_REGION: expected cn-beijing or ap-southeast-1')
    return region


class ReminderLimit(BudgetUnknown):
    """A known count or monetary limit denied the call before dispatch."""


class ReminderDuplicate(BudgetUnknown):
    """This card was already asked about today."""


def _charged(db):
    """What this service has cost or holds: settled rows at their price, unsettled or unpriced rows at the full hold."""
    hold, charged = LIMITS['model'][1] * CNY_SCALE, 0
    for state, raw in db.execute('SELECT state,receipt FROM attempt WHERE id GLOB ?', (SERVICE + ':*',)):
        price = _price_receipt('model', raw) if state == 'RECEIVED' else None
        charged += hold if price is None else price
    return charged


class ReminderBudget:
    def __init__(self, authorization, *, region=None, environ=None):
        self.authorization = authorization
        self.region = resolve_region(region, environ=environ)
        self.endpoint = REGION_ENDPOINTS[self.region]

    def begin(self, key):
        """Reserve exactly one upstream call for the card `key` (64 hex) and return its attempt id."""
        self.authorization.check_date()
        if type(key) is not str or re.fullmatch('[0-9a-f]{64}', key) is None:
            raise BudgetUnknown('invalid reminder advice key')
        day = self.authorization.clock().astimezone(BEIJING).date().isoformat()
        attempt = f'{SERVICE}:{day}:{key}'
        record = canonical(dict(service=SERVICE, day=day, model_id=MODEL, region=self.region))
        check_model_budget()
        with self.authorization.mutation() as db:
            if db.execute('SELECT 1 FROM attempt WHERE id=?', (attempt,)).fetchone():
                raise ReminderDuplicate('original reminder call already reserved')
            today, = db.execute('SELECT count(*) FROM attempt WHERE id GLOB ?', (f'{SERVICE}:{day}:*',)).fetchone()
            if today >= DAILY_CALLS:
                raise ReminderLimit('daily reminder advice allowance exhausted')
            if _charged(db) + LIMITS['model'][1] * CNY_SCALE > SUBLIMIT:
                raise ReminderLimit('reminder advice authorization ceiling')
            counts, estimates, holds = authorization_usage(db)
            if (counts['model'] >= m4_limit('model_calls', LIMITS['model'][0])
                    or estimates['model'] + holds['model'] + LIMITS['model'][1] * CNY_SCALE
                    > min(MODEL_STOP_CNY, m4_limit('model_cny', MODEL_TOTAL_CNY)) * CNY_SCALE):
                raise ReminderLimit('shared model authorization ceiling')
            db.execute("INSERT INTO attempt VALUES(?,?,?,'INTENT',NULL)",
                       (attempt, 'model', hashlib.sha256(record).hexdigest()))
        return attempt

    def finish(self, attempt, supplier_id, usage):
        """Settle with the supplier's reply id and its `prompt_tokens`, `completion_tokens`, `total_tokens`. The receipt
        names the model, region and endpoint `authorization_budget.MODEL_PRICES` prices."""
        self.authorization.finish(attempt, dict(
            service=SERVICE, model_id=MODEL, region=self.region, endpoint=self.endpoint,
            receipt_sha256=hashlib.sha256(f'{MODEL}:{supplier_id}'.encode()).hexdigest(), usage=usage))
