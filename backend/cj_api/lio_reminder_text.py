"""A-7 (#2851): the worker's side of the model-written closing advice on a trip reminder card.

The api never calls a model. It asks `ReminderAdvice.lookup` (over the private socket, deploy/hk/reminder_advice_relay)
for the advice already written for a card. Only after the final authorization check can the API enqueue a miss.
One background thread asks Alibaba Cloud DashScope Qwen (compatible mode; cn-beijing default or ap-southeast-1),
once, and keeps the answer only when `reminder_text_writer.write` would show it. The next read of that card finds it.

The worker keys advice by the name-free model request. Only the accepted advice
(sentences from `reminder_advice`'s closed list) or NULL is cached. No account, trip id or item name is stored.
"""
from collections import OrderedDict
from datetime import datetime
import hashlib
from http.client import HTTPException, HTTPSConnection
import json
import logging
import re
import socket
import sqlite3
import sys
from threading import Condition, Lock, Thread, Timer
import time
import unicodedata

from cj_feasibility import reminder_advice, reminder_text as rt, reminder_text_writer as writer
from cj_feasibility.reminders import BEIJING
from cj_strict_json import reject_duplicates
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.reminder_budget import DEFAULT_REGION, MODEL, ReminderDuplicate, ReminderLimit, resolve_region

from .voice_lens_config import PROVIDER_DASHSCOPE_CN, PROVIDER_DASHSCOPE_SG, assert_provider_allowed

LOGGER = logging.getLogger(__name__)
PROMPT_VERSION = 'reminder-advice.1'
REGION_HOSTS = {
    'cn-beijing': 'dashscope.aliyuncs.com',
    'ap-southeast-1': 'dashscope-intl.aliyuncs.com',
}
HOST = REGION_HOSTS[DEFAULT_REGION]
TARGET = '/compatible-mode/v1/chat/completions'
SOCKET_TIMEOUT = 10
TOTAL_TIMEOUT = 20
MAX_RESPONSE = 64 * 1024
KEPT_SECONDS = 7 * 86_400     # an accepted advice
REFUSED_SECONDS = 86_400      # "asked, nothing usable": not asked again for a day
MAX_ROWS = 5000
MAX_QUEUE = 200
PAUSE_SECONDS = 600           # after a limit or an unreadable ledger, no call at all for this long
FAILURES_TO_PAUSE = 3         # calls in a row with no usable reply (each may hold money in the ledger) ...
FAILURE_PAUSE_SECONDS = 3600  # ... stop all calls for this long


def resolve_dashscope_endpoint(region=None, *, environ=None):
    """Return validated `(region, host)` for DashScope compatible mode, enforcing ADR-0020 allowlist."""
    resolved = resolve_region(region, environ=environ)
    host = REGION_HOSTS[resolved]
    provider = PROVIDER_DASHSCOPE_SG if resolved == 'ap-southeast-1' else PROVIDER_DASHSCOPE_CN
    assert_provider_allowed(provider, model=MODEL, host=host)
    return resolved, host


def model_request(record, language, name):
    """The writer's request plus the sentences this card may show: anything else would be refused after it was paid."""
    request = writer.request(record, language, name=name)
    allowed = sorted(frozenset().union(*(reminder_advice.CLAUSES[language].get(kind, ())
                                         for kind in reminder_advice._lists_for(record))))
    request['system'] += ('\nUse only these sentences, copied exactly, one or two of them: '
                          + json.dumps(allowed, ensure_ascii=False))
    return request


# Row 1f of docs/privacy/outbound-dataflow.md: no full address goes to the model. Weather alert text is checked by
# what it may contain, not by what an address looks like (#3385, 总控 12-18): after hidden characters are removed and
# the text is folded, every safe format below is taken out; any character that is not a letter, a number, a space or
# ordinary punctuation that is left over (a dot of any kind, a slash, a colon, @, a bracket ...) keeps the template.
# A safe format is added only with an official alert that uses it.
_INVISIBLE = re.compile('[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0'
                        '\U000e0100-\U000e01ef]')
_SAFE_FORMATS = re.compile(
    # The warning level suffix of China's alert system (国家预警信息发布中心), e.g. 中央气象台发布暴雨蓝色预警[Ⅳ级/一般]
    # (nmc.cn alarm pages); NFKC folds Ⅳ to IV. English renderings read [Level IV/General].
    r'\[(?:I{1,3}|IV)级/(?:特别严重|严重|较重|一般)\]'
    r'|\[Level (?:I{1,3}|IV)/[A-Za-z ]{1,30}\]')
# A degree sign cannot spell a host or a path, and cold and heat alerts nearly always carry one (总控 12-18).
_ORDINARY = frozenset(' ，、；！？（）《》“”‘’—…-–,;!?()\'"℃°')
_OTHER_SPELLINGS = re.compile(r'[點点]\s?[a-z]{2,}', re.IGNORECASE)  # example点com; rt._LINK covers "dot com"


def _looks_like_address(text):
    if type(text) is not str:
        return True
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf')
    # A full-width colon is Chinese punctuation (大风黄色预警：阵风可达8级); folded it would read as ':'.
    text = _INVISIBLE.sub('', rt._fold(_INVISIBLE.sub('', text).replace('：', '，')))
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf')
    if rt._LINK.search(text) or _OTHER_SPELLINGS.search(text):
        return True
    rest = _SAFE_FORMATS.sub(' ', text)
    return any(not (ch in _ORDINARY or ch.isspace() or unicodedata.category(ch)[0] in 'LN') for ch in rest)


def card_key(record, language, name):
    """The cache key of a card, or None for a card no model text can go on."""
    try:
        if record.get('kind') not in rt.WORDED or language not in rt.LANGUAGES:
            return None
        # Alert titles and sender names are supplier text. A link must never reach the model,
        # even if the card's output check would reject it later.
        if record['kind'] == 'weather_alert':
            fields = [record['facts'].get('event_name', ''), record['facts']['headline'],
                      *(source['title'] for source in record['sources'])]
            if any(_looks_like_address(text) for text in fields):
                return None
        fixed = rt.template(record, language)
        if fixed is None:
            return None
        if record['kind'] in ('booking_release', 'closed_day') and writer._closing_split(fixed.body) is None:
            return None  # a one-sentence template has no closing advice to replace
        local = json.dumps([PROMPT_VERSION, model_request(record, language, name=None)], ensure_ascii=False, sort_keys=True)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return None
    return hashlib.sha256(local.encode()).hexdigest()


class DashScopeAdvice:
    """One non-streaming JSON call to Alibaba Cloud DashScope Qwen (`qwen3.8-flash`), thinking off.
    `reserve` runs after DNS and TLS and before the request is written, so a call that cannot be sent is not charged."""

    def __init__(self, api_key, *, region=None, environ=None, connection=None, total_timeout=TOTAL_TIMEOUT):
        if type(api_key) is not str or not api_key:
            raise ValueError('server-side DashScope key required')
        resolved_region, host = resolve_dashscope_endpoint(region, environ=environ)
        self._api_key = api_key
        self._region = resolved_region
        self._host = host
        self._connection = connection or (lambda: HTTPSConnection(self._host, timeout=SOCKET_TIMEOUT))
        self._total = total_timeout

    @property
    def region(self):
        return self._region

    @property
    def host(self):
        return self._host

    def generate(self, request, reserve):
        """Return supplier id, usage and text (None for an unfinished generation). Refuse invalid receipts."""
        body = json.dumps(dict(
            model=MODEL, messages=[dict(role='system', content=request['system']), *request['messages']],
            max_tokens=request['max_tokens'], temperature=request['temperature'],
            response_format={'type': 'json_object'}, enable_thinking=False, stream=False),
            ensure_ascii=False).encode()
        connection = self._connection()
        expired = []

        def expire():
            expired.append(True)
            open_socket = getattr(connection, 'sock', None)
            if open_socket is not None:
                try:  # `close` alone does not wake a thread blocked in `read`
                    open_socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            connection.close()

        deadline = Timer(self._total, expire)
        deadline.daemon = True
        deadline.start()
        try:
            connection.connect()
            connection.auto_open = 0  # a connection the deadline closed is not silently opened again
            reserve()
            if expired:
                raise ValueError('deadline passed before the request was sent')
            connection.request('POST', TARGET, body, {'Authorization': 'Bearer ' + self._api_key,
                                                      'Content-Type': 'application/json'})
            response = connection.getresponse()
            data = response.read(MAX_RESPONSE + 1)
            if response.status != 200 or len(data) > MAX_RESPONSE:
                raise ValueError('unusable reply')
            reply = json.loads(data, object_pairs_hook=reject_duplicates(ValueError, 'duplicate DashScope field'))
            if 'model' in reply and reply['model'] != MODEL:
                raise ValueError('unexpected receipt')
            choice, = reply['choices']
            supplier, text = reply['id'], choice['message']['content']
            usage = {k: reply['usage'][k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
            if (type(supplier) is not str or not 1 <= len(supplier) <= 256 or type(text) is not str
                    or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in usage.values())
                    or not 0 < usage['total_tokens'] == usage['prompt_tokens'] + usage['completion_tokens']
                    or self._api_key in text):
                raise ValueError('unexpected receipt')
            if choice['finish_reason'] != 'stop':
                # The usage is known even if the advice was cut off. Settle it, then keep the template.
                text = None
        except (KeyError, TypeError, IndexError, HTTPException, AttributeError):
            raise ValueError('unusable reply') from None
        finally:
            deadline.cancel()
            connection.close()
        return supplier, usage, text


class AdviceCache:
    def __init__(self, path, *, clock=time.time):
        self._path, self._clock = str(path), clock
        with self._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS advice(key TEXT PRIMARY KEY, advice TEXT, at INTEGER NOT NULL)')

    def _connect(self):
        return sqlite3.connect(self._path, timeout=2)

    def get(self, key):
        """(known, advice): known is False when the card was never asked about or its row has expired."""
        db = self._connect()
        try:
            row = db.execute('SELECT advice, at FROM advice WHERE key=?', (key,)).fetchone()
        finally:
            db.close()
        if row is None:
            return False, None
        advice, at = row
        if self._clock() - at > (REFUSED_SECONDS if advice is None else KEPT_SECONDS):
            return False, None
        return True, advice

    def put(self, key, advice):
        db = self._connect()
        try:
            with db:
                db.execute('INSERT OR REPLACE INTO advice VALUES(?,?,?)', (key, advice, int(self._clock())))
                db.execute('DELETE FROM advice WHERE key IN (SELECT key FROM advice ORDER BY at DESC, rowid DESC '
                           'LIMIT -1 OFFSET ?)', (MAX_ROWS,))
        finally:
            db.close()


class ReminderAdvice:
    def __init__(self, cache, model, budget, known_names, *, clock=time.monotonic, now=lambda: datetime.now(BEIJING)):
        self._cache, self._model, self._budget, self._known_names = cache, model, budget, known_names
        self._clock, self._now = clock, now
        self._queue = OrderedDict()
        self._lock = Lock()
        self._wake = Condition(self._lock)
        self._paused_until = 0.0
        self._failures = 0
        self._stopped = False

    def lookup(self, items):
        """Read the cache without dispatching or reserving a call."""
        answers = []
        for record, language, name in items:
            key = card_key(record, language, name)
            answers.append(None if key is None else self._cache.get(key)[1])
        return answers

    def enqueue(self, items):
        """The API has released this snapshot. Do not keep the display name."""
        for record, language, name in items:
            key = card_key(record, language, name)
            if key is None or self._cache.get(key)[0]:
                continue
            with self._lock:
                if key not in self._queue and len(self._queue) < MAX_QUEUE:
                    self._queue[key] = (record, language)
                    self._wake.notify()

    def work_once(self):
        """Write the advice of one queued card. False when there was nothing to do."""
        with self._lock:
            if not self._queue or self._clock() < self._paused_until:
                return False
            key, (record, language) = self._queue.popitem(last=False)
        if self._cache.get(key)[0]:
            return True
        outcome = {}

        def complete(_):
            attempt = None

            def reserve():
                nonlocal attempt
                attempt = self._budget.begin(key)

            try:
                # The display name can contain arbitrary traveler text. The API applies it only at display time.
                supplier, usage, text = self._model.generate(model_request(record, language, name=None), reserve)
                self._budget.finish(attempt, supplier, usage)
                if text is None:
                    raise ValueError('unfinished reminder generation')
            except Exception as error:  # `write` turns any of these into the template; what happened is kept here
                outcome['error'] = error
                raise
            outcome['text'] = text
            return text

        worded = writer.write(complete, record, language, known_names=self._known_names(), now=self._now())
        error = outcome.get('error')
        if isinstance(error, ReminderDuplicate):
            self._cache.put(key, None)  # asked earlier today and nothing was kept
        elif isinstance(error, (ReminderLimit, BudgetUnknown)):
            with self._lock:
                self._paused_until = self._clock() + PAUSE_SECONDS
                self._queue.clear()
            print('ALERT reminder_advice_paused', file=sys.stderr, flush=True)
        elif error is not None:
            self._cache.put(key, None)
            with self._lock:
                self._failures += 1
                if self._failures >= FAILURES_TO_PAUSE:
                    self._failures = 0
                    self._paused_until = self._clock() + FAILURE_PAUSE_SECONDS
                    self._queue.clear()
                    print('ALERT reminder_advice_supplier_failing error_type=' + type(error).__name__,
                          file=sys.stderr, flush=True)
        else:
            with self._lock:
                self._failures = 0
            shown = worded is not None and worded[1] == rt.MODEL
            self._cache.put(key, writer.parse(outcome['text']) if shown else None)
        return True

    def start(self):
        def loop():
            while True:
                with self._lock:
                    while not self._stopped and (not self._queue or self._clock() < self._paused_until):
                        self._wake.wait(timeout=5)
                    if self._stopped:
                        return
                try:
                    self.work_once()
                except Exception as error:  # the thread outlives one bad card; only the type is logged
                    LOGGER.warning('reminder_advice_failed error=%s', type(error).__name__)
                    time.sleep(1)

        thread = Thread(target=loop, daemon=True, name='reminder-advice')
        thread.start()
        return thread

    def stop(self):
        with self._lock:
            self._stopped = True
            self._wake.notify_all()
