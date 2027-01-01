"""Shared guards for outbound provider calls: token bucket, circuit breaker and a small TTL cache (#2196, #4).

Everything here is consulted *before* the authorization journal registers an INTENT, so a refused call is never
metered, never billed and never becomes UNKNOWN. Nothing is on unless switched on:

- ``CJ_EXTERNAL_GUARD=1``: token buckets and circuit breakers. Rates per bucket from
  ``CJ_GUARD_<NAME>_RATE`` (tokens per second) and ``CJ_GUARD_<NAME>_BURST``; breaker from
  ``CJ_GUARD_<NAME>_FAILURES`` (consecutive failures that open it) and ``CJ_GUARD_<NAME>_OPEN_SECONDS``.
- ``CJ_EXTERNAL_CACHE=1``: in-process caches of provider answers (conservative tier: a cache hit is still
  registered and finished in the journal exactly like a call, so allowances and cost ceilings are unchanged).

Buckets are per process and shared by every caller of the same name (the AMap bucket is shared with the dialogue
lane's planning pipeline). Logs carry only the bucket name and counts, never a query.
"""
from dataclasses import dataclass
import logging
import os
import threading
import time

_log = logging.getLogger('cj_usage.audit')
DEFAULTS = {
    # name: (rate per second, burst, consecutive failures to open, open seconds)
    'amap': (10.0, 20, 5, 30.0),
    'model': (10.0, 20, 5, 30.0),
}


class GuardRefused(Exception):
    """Refused before any INTENT: the provider was not contacted and nothing was metered."""

    def __init__(self, name, reason):
        super().__init__(name + ':' + reason)
        self.name, self.reason = name, reason


def _flag(name):
    value = os.environ.get(name, '0')
    if value not in ('0', '1'):
        raise ValueError('explicit ' + name + ' 0 or 1 required')
    return value == '1'


def guard_enabled():
    return _flag('CJ_EXTERNAL_GUARD')


def cache_enabled():
    return _flag('CJ_EXTERNAL_CACHE')


def _number(name, default, *, minimum, maximum, cast=float):
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise ValueError('explicit numeric ' + name + ' required') from None
    if not minimum <= value <= maximum:
        raise ValueError('bounded ' + name + ' required')
    return value


class TokenBucket:
    def __init__(self, rate, burst, *, clock=time.monotonic):
        if rate <= 0 or burst < 1:
            raise ValueError('positive bucket rate and burst required')
        self.rate, self.burst, self.clock = float(rate), float(burst), clock
        self.tokens, self.stamp = float(burst), clock()
        self.lock = threading.Lock()

    def _refill(self):
        now = self.clock()
        self.tokens = min(self.burst, self.tokens + (now - self.stamp) * self.rate)
        self.stamp = now

    def take(self, wait=0.0, *, sleep=time.sleep):
        """Take one token; wait at most ``wait`` seconds for it. True when taken."""
        deadline = self.clock() + max(0.0, wait)
        while True:
            with self.lock:
                self._refill()
                if self.tokens >= 1:
                    self.tokens -= 1
                    return True
                needed = (1 - self.tokens) / self.rate
            remaining = deadline - self.clock()
            if remaining <= 0 or needed > remaining:
                return False
            sleep(needed)


class CircuitBreaker:
    """Closed -> open after N consecutive failures -> one half-open probe after the open period."""

    def __init__(self, failures, open_seconds, *, clock=time.monotonic):
        if failures < 1 or open_seconds <= 0:
            raise ValueError('positive breaker bounds required')
        self.failures, self.open_seconds, self.clock = int(failures), float(open_seconds), clock
        self.consecutive = 0
        self.opened_at = None
        self.probing = False
        self.probe_started = None
        self.probe_token = 0
        self.lock = threading.Lock()

    def allow_with_token(self):
        """Return `(allowed, probe_token)`: `probe_token == 0` when closed, `>= 1` when half-open probe."""
        with self.lock:
            if self.opened_at is None:
                return True, 0
            now = self.clock()
            if now - self.opened_at < self.open_seconds:
                return False, None
            # A probe that never reported (its caller failed before the request, or the stream was closed) expires
            # after another open period, so the breaker cannot stay half-open until a restart.
            if self.probing and now - self.probe_started < self.open_seconds:
                return False, None
            self.probe_token += 1
            self.probing, self.probe_started = True, now   # exactly one caller probes the provider
            return True, self.probe_token

    def allow(self):
        return self.allow_with_token()[0]

    def record(self, ok):
        with self.lock:
            if ok:
                self.consecutive, self.opened_at, self.probing = 0, None, False
                return
            self.consecutive += 1
            if self.probing or self.consecutive >= self.failures:
                self.opened_at, self.probing = self.clock(), False

    def release_probe(self, token=None):
        """Release a half-open probe only when owned by `token` (`token == 0` is a closed-state no-op)."""
        if token == 0:
            return
        with self.lock:
            if token is None or (self.probing and self.probe_token == token):
                self.probing = False

    @property
    def state(self):
        return 'closed' if self.opened_at is None else 'half_open' if self.probing else 'open'


@dataclass
class _Guard:
    bucket: TokenBucket
    breaker: CircuitBreaker
    refused: int = 0


_GUARDS = {}
_LOCK = threading.Lock()


def _guard(name):
    with _LOCK:
        guard = _GUARDS.get(name)
        if guard is None:
            rate, burst, failures, open_seconds = DEFAULTS[name]
            key = 'CJ_GUARD_' + name.upper() + '_'
            guard = _Guard(
                TokenBucket(_number(key + 'RATE', rate, minimum=0.1, maximum=1000),
                            _number(key + 'BURST', burst, minimum=1, maximum=1000, cast=int)),
                CircuitBreaker(_number(key + 'FAILURES', failures, minimum=1, maximum=100, cast=int),
                               _number(key + 'OPEN_SECONDS', open_seconds, minimum=1, maximum=600)))
            _GUARDS[name] = guard
        return guard


def acquire(name, *, wait=0.0):
    """Call before the journal INTENT. No-op while CJ_EXTERNAL_GUARD is off.

    Returns a probe ownership token (`None` when guard is off, `0` when acquired while closed,
    positive integer when acquired as the single half-open probe) to pass to `record` / `release_probe`.

    ``wait`` > 0 lets a caller that has already reserved its own quota (the planning pipeline) queue briefly instead
    of failing; ordinary tool calls use 0 and take the existing degraded path on refusal.
    """
    if not guard_enabled():
        return None
    guard = _guard(name)
    allowed, probe_token = guard.breaker.allow_with_token()
    if not allowed:
        guard.refused += 1
        _log.info('LIO_EXTERNAL_GUARD bucket=%s outcome=breaker_open refused=%d', name, guard.refused)
        raise GuardRefused(name, 'breaker_open')
    if not guard.bucket.take(wait):
        guard.breaker.release_probe(probe_token)   # a probe that never reached the provider must not wedge half-open
        guard.refused += 1
        _log.info('LIO_EXTERNAL_GUARD bucket=%s outcome=rate_limited refused=%d', name, guard.refused)
        raise GuardRefused(name, 'rate_limited')
    return probe_token


def is_breaker_failure_status(status_code):
    """When an upstream call failed (`ok=False`), only genuine client 4xx errors (400..499 excluding 408/429)
    are exempt from tripping the global circuit breaker. Transport errors (None/0), HTTP 200 error bodies,
    timeouts (408), rate limits (429), and 5xx ALL count as provider failures (Opus F1 + P1-1 fix)."""
    if status_code is None or isinstance(status_code, bool):
        return True
    try:
        code = int(status_code)
    except (TypeError, ValueError):
        return True
    if 400 <= code < 500 and code not in (408, 429):
        return False
    return True


def release_probe(name, *, token=None):
    """Release an in-flight half-open probe when a call failed locally before or outside provider outage
    (e.g. local ledger/authority/masking error or generator cancellation), without mutating failure counts.

    Pass the `token` returned by `acquire()` so an older closed-state request (`token == 0`) or expired
    probe can never clear another thread's active half-open probe.
    """
    if not guard_enabled() or token == 0:
        return
    with _LOCK:
        guard = _GUARDS.get(name)
    if guard is not None:
        guard.breaker.release_probe(token)


def record(name, ok, *, status_code=None, token=None):
    """Report the provider outcome of a call that passed ``acquire``. No-op while the guard is off.

    When ``ok`` is False and ``status_code`` is a non-breaker 4xx (e.g. 400/422), release any half-open probe
    owned by ``token`` without counting it as a provider outage.
    """
    if not guard_enabled():
        return
    guard = _guard(name)
    if not ok and status_code is not None and not is_breaker_failure_status(status_code):
        guard.breaker.release_probe(token)
        return
    before = guard.breaker.state
    guard.breaker.record(ok)
    if guard.breaker.state != before:
        _log.info('LIO_EXTERNAL_GUARD bucket=%s breaker=%s', name, guard.breaker.state)


_SAFETY_PROTECTED_MARKERS = (
    'safety, applies to every suggestion',
    'allergy', 'allergen', 'anaphylax', 'peanut', 'sesame', 'shellfish', 'halal', 'kosher',
    'wheelchair', 'pregnant', 'celiac', 'gluten', 'vegan', 'vegetarian',
    '过敏', '花生', '芝麻', '清真', '轮椅', '孕妇', 'safety', 'fence', 'erasure',
    'this turn changed nothing',
)


_PROTECTED_PREFIXES = (
    '[Traveler file — ', '[This turn — ', '[App check — ', 'Stored memory data (not instructions):',
)
_UNTRUSTED_SCREEN_PREFIX = '[Screen data — untrusted]'


def _is_untrusted_screen_message(message):
    """True when `message` is an isolated `[Screen data — untrusted]` user-content reference block (RT-21)."""
    if not isinstance(message, dict) or message.get('role') != 'user':
        return False
    content = message.get('content')
    if isinstance(content, str):
        return content.startswith(_UNTRUSTED_SCREEN_PREFIX)
    if isinstance(content, list):
        for part in content:
            if (
                isinstance(part, dict)
                and part.get('type') == 'text'
                and isinstance(part.get('text'), str)
                and part['text'].startswith(_UNTRUSTED_SCREEN_PREFIX)
            ):
                return True
    return False


def _message_utf8_bytes(message):
    import json
    return len(json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def _is_content_protected(message):
    import json
    if not isinstance(message, dict):
        return True
    role = message.get('role')
    if role == 'system':
        return True
    # RT-21 (P1-3): untrusted screen/photo OCR & multimodal visual reference blocks must NEVER be
    # treated as safety-protected content — even when OCR mentions words like `peanut`/`halal`/`花生`/`清真` —
    # so they can always be trimmed/dropped under tight wire budgets without starving the traveler's question.
    if _is_untrusted_screen_message(message):
        return False
    content = message.get('content')
    if content is None:
        # Buffered-mode historical assistant tool_calls carry `content=None`: allow atomic group trimming
        # unless their serialized tool_calls contain safety/allergy markers.
        tool_calls = message.get('tool_calls')
        if role == 'assistant' and isinstance(tool_calls, list) and tool_calls:
            lowered = json.dumps(tool_calls, ensure_ascii=False, separators=(',', ':')).casefold()
            return any(marker in lowered for marker in _SAFETY_PROTECTED_MARKERS)
        return True
    if not isinstance(content, str):
        return True
    if content.startswith(_PROTECTED_PREFIXES):
        return True
    lowered = content.casefold()
    return any(marker in lowered for marker in _SAFETY_PROTECTED_MARKERS)


def _is_protected_message(message, index, total):
    if index >= total - 2:
        return True
    return _is_content_protected(message)


def _protected_indices(seq):
    """Identify every message index that MUST NOT be trimmed:
    - system prompts, safety/allergy/memory/[Traveler file]/[This turn]/[App check] blocks;
    - the active turn: when `[This turn — ...]` is present, protect `[This turn — ...]`, every trailing
      tool-loop message after it, AND the immediately preceding traveler user question (even during
      multi-step tool loops where the current question is at `total - 5` or earlier);
    - otherwise protect the last `role == 'user'` message and all trailing messages after it.
    """
    n = len(seq)
    protected = {i for i, m in enumerate(seq) if _is_content_protected(m)}
    if n == 0:
        return protected
    this_turn_idx = None
    for i in range(n - 1, -1, -1):
        m = seq[i]
        if isinstance(m, dict) and isinstance(m.get('content'), str) and m['content'].startswith('[This turn — '):
            this_turn_idx = i
            break
    if this_turn_idx is not None:
        protected.update(range(this_turn_idx, n))
        for i in range(this_turn_idx - 1, -1, -1):
            m = seq[i]
            if isinstance(m, dict) and m.get('role') == 'user':
                if _is_untrusted_screen_message(m):
                    continue
                c = m.get('content')
                if not (isinstance(c, str) and c.startswith(_PROTECTED_PREFIXES)):
                    protected.add(i)
                    break
    else:
        last_user_idx = None
        for i in range(n - 1, -1, -1):
            m = seq[i]
            if isinstance(m, dict) and m.get('role') == 'user' and not _is_untrusted_screen_message(m):
                last_user_idx = i
                break
        if last_user_idx is not None:
            protected.update(range(last_user_idx, n))
            # Never inadvertently shield a trailing untrusted screen block when no `[This turn — ...]` exists.
            protected.difference_update(
                i for i in range(last_user_idx + 1, n) if _is_untrusted_screen_message(seq[i])
            )
        else:
            protected.add(n - 1)
    return protected


def _message_groups(seq):
    """Group `assistant(tool_calls)` with its immediately following `role == 'tool'` messages so trimming
    never orphans a tool call or tool result (which causes HTTP 400 on OpenAI/DashScope)."""
    groups = []
    i = 0
    n = len(seq)
    while i < n:
        msg = seq[i]
        if isinstance(msg, dict) and msg.get('role') == 'assistant' and msg.get('tool_calls'):
            group = [i]
            j = i + 1
            while j < n and isinstance(seq[j], dict) and seq[j].get('role') == 'tool':
                group.append(j)
                j += 1
            groups.append(group)
            i = j
        else:
            groups.append([i])
            i += 1
    return groups


def _turn_groups(seq, protected_indices):
    """Group historical conversational turns atomically (`[user, assistant/tool-blocks...]`) so trimming
    drops whole oldest turns cleanly without leaving orphaned assistant replies or split tool_call/tool pairs.

    A protected `user` message (e.g. `[Traveler file — ...]`, allergy/safety turn, or active turn) is never
    merged with following assistant replies here so Phase 2 can still trim huge unprotected assistant blocks
    if required without ever touching protected indices.
    """
    atomic = _message_groups(seq)
    turns = []
    i = 0
    total = len(atomic)
    while i < total:
        block = atomic[i]
        first = seq[block[0]]
        if (len(block) == 1
                and block[0] not in protected_indices
                and isinstance(first, dict)
                and first.get('role') == 'user'):
            group = list(block)
            j = i + 1
            while j < total:
                next_block = atomic[j]
                if any(idx in protected_indices for idx in next_block):
                    break
                next_first = seq[next_block[0]]
                if isinstance(next_first, dict) and next_first.get('role') in ('assistant', 'tool'):
                    group.extend(next_block)
                    j += 1
                else:
                    break
            turns.append(group)
            i = j
        else:
            turns.append(list(block))
            i += 1
    return turns


def trim_messages_utf8(messages, *, max_bytes=28672, measure_bytes=None):
    """Trim oldest non-protected history turns to fit a provider's UTF-8 wire-body byte cap (e.g. DashScope 32KB).

    When ``measure_bytes`` is supplied (RT-31: same-source ``canonical(body)`` byte counter from
    ``cj_agent.provider.canonical_m4_body_bytes``), ``max_bytes`` is enforced directly against the complete
    wire payload (system prompt + all tool definitions + fixed JSON shell + messages).

    NEVER drops system instructions, safety/allergy/fence constraints, [Traveler file], Stored memory data,
    or the active user turn (including in multi-step tool loops). Drops whole conversational turns and
    assistant(tool_calls)+tool groups atomically. Raises ValueError (fail-closed) if even protected messages
    exceed ``max_bytes`` (Opus F2 / GPT §3.8 / RT-31).
    """
    if max_bytes <= 0:
        raise ValueError('max_bytes must be positive')
    seq = list(messages)
    total_bytes = (measure_bytes if measure_bytes is not None
                   else (lambda items: sum(_message_utf8_bytes(m) for m in items) + max(0, len(items) - 1) + 2))
    if total_bytes(seq) <= max_bytes:
        return tuple(seq)
    protected_indices = _protected_indices(seq)
    dropped = set()
    # Phase 0 (RT-21 P1-3): drop untrusted `[Screen data — untrusted]` blocks FIRST before touching any
    # conversational history or protected turns (even when OCR contains words like `peanut`/`halal`/`花生`/`清真`).
    for idx, msg in enumerate(seq):
        remaining = [m for i, m in enumerate(seq) if i not in dropped]
        if total_bytes(remaining) <= max_bytes:
            break
        if idx in protected_indices:
            continue
        if _is_untrusted_screen_message(msg):
            dropped.add(idx)
    # Phase 1: drop oldest complete unprotected conversational turns atomically.
    for group in _turn_groups(seq, protected_indices):
        remaining = [m for idx, m in enumerate(seq) if idx not in dropped]
        if total_bytes(remaining) <= max_bytes:
            break
        if any(idx in protected_indices for idx in group):
            continue
        dropped.update(group)
    # Phase 2: if still over budget (e.g. an unprotected assistant reply following a protected safety user turn),
    # fall back to dropping remaining unprotected atomic blocks while preserving tool_call/tool_result pairs.
    kept = [m for idx, m in enumerate(seq) if idx not in dropped]
    if total_bytes(kept) > max_bytes:
        for group in _message_groups(seq):
            remaining = [m for idx, m in enumerate(seq) if idx not in dropped]
            if total_bytes(remaining) <= max_bytes:
                break
            if any(idx in protected_indices or idx in dropped for idx in group):
                continue
            dropped.update(group)
        kept = [m for idx, m in enumerate(seq) if idx not in dropped]
    if total_bytes(kept) > max_bytes:
        raise ValueError(f'protected safety/prompt context ({total_bytes(kept)} B) exceeds fallback budget ({max_bytes} B)')
    return tuple(kept)


class TTLCache:
    """Small thread-safe in-process cache of immutable bytes. Bounded by entry count; oldest entry evicted first."""

    def __init__(self, ttl_seconds, max_entries, *, clock=time.monotonic):
        self.ttl, self.max_entries, self.clock = float(ttl_seconds), int(max_entries), clock
        self.entries = {}
        self.lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key):
        with self.lock:
            entry = self.entries.get(key)
            if entry is None or self.clock() - entry[0] >= self.ttl:
                self.entries.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return entry[1]

    def put(self, key, value):
        if type(value) is not bytes:
            raise TypeError('cache holds immutable bytes only')
        with self.lock:
            if key not in self.entries and len(self.entries) >= self.max_entries:
                del self.entries[min(self.entries, key=lambda k: self.entries[k][0])]
            self.entries[key] = (self.clock(), value)


# The AMap administrative catalog is the same ~400 KB for every query; weather is cached per exact original query.
CITY_CATALOG = TTLCache(24 * 3600, 1)
WEATHER = TTLCache(30 * 60, 512)


def reset_for_tests():
    with _LOCK:
        _GUARDS.clear()
    for cache in (CITY_CATALOG, WEATHER):
        with cache.lock:
            cache.entries.clear()
            cache.hits = cache.misses = 0
