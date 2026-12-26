"""Which earlier messages a RUN really handed a model, as original text (P-3 follow-up, #2643; CJ_LIO_MEMORY_MASK).

P-3 withholds an earlier reply once a stopped item's origin or an erased original sits before it in the conversation,
or was taken before it in another conversation of the account (`cj_api.lio_memory_mask`, the "cutoffs"), because the
reply may repeat the traveler's words it saw. A reply written after
the stop saw a placeholder, and one far past the origin never saw it at all, yet both stay withheld forever. This record
lets the mask ask what each reply really saw instead.

While a RUN works, every reader that hands earlier traveler originals or earlier replies to a model notes the message ids
here, keyed by the RUN (`note`). The readers are listed in `READERS`; `test_lio_context_given` fails when a new module
reads `raw_input` or reply text without being listed. A reader that shows a placeholder instead of the text does not
note that message (`suspended`: the read-only answer context reads originals without noting them and then notes only
those it shows as text). The suspension is a context variable: a reader in another thread, or in an asyncio task
created outside the `suspended` block, still notes; a task created inside the block copies the context and does not,
so none is created there.

The notes live in this process: every reader that notes runs inside the worker's own call stack for the RUN (the
national, planning and exploration hosts, including the pipeline fan-out, which uses no threads), in the same process
as the worker that writes the record. A reader moved to another process or thread must call `fail(run_id)` instead,
so the record is incomplete rather than silently short.

Derived data a model may also see (the current Trip and its drafts, NEEDS, travel context actions, stored profile or
planning facts) marks the RUN `derived` (reminders 618): the worker's connections carry a noting cursor (`instrument`,
`running`) that marks a RUN whose statements touched rows of those tables, and the two stored-context readers mark it
too. Trip and draft versions are kept as `trips`/`drafts` ({t: sha256("trip:"+id), v: version}) for R-1a's clearing
watermark (#2665). Until that lands, a derived reply keeps the rule before records (`cj_api.lio_memory_mask`).

At completion the worker writes the effect `lio_context_given:{"memory":..,"originals":[..],"replies":[..],
"derived":..,"trips":[..],"drafts":[..],"complete":true}`: `sha256(message_id)` only, never text. `memory` says whether the RUN had a Memory run at all, so a
reply that had none counts as given no Memory. More than MAX_IDS ids, or a reader that failed to note, gives
`complete=false`, read as no record (the old rule). The record is written only with CJ_LIO_MEMORY_MASK=on, like
`lio_memory_given`, and is kept the same way (with the RUN, until the account is deleted).
"""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
import re
import threading

CONTEXT_EFFECT = 'lio_context_given:'
MAX_IDS = 400
MAX_VERSIONS = 64
MAX_EFFECT_BYTES = 1800  # stay safely under Postgres B-Tree v4 2,704 B max on cj_run_one_effect (scope + run_id + value)
MAX_RUNS = 1024          # RUNs noting at once; the oldest are forgotten first (their record is then incomplete)
_DIGEST = re.compile(r'[0-9a-f]{64}')
_KEYS = frozenset(('memory', 'originals', 'replies', 'derived', 'trips', 'drafts', 'complete'))

# Modules that read earlier originals (`raw_input`) or earlier replies (`text_delta`) for a model, each noting here, and
# modules that read them for something else (display, smoke, erasure, write checks), with why. The guard test keeps it.
READERS = {
    'backend/cj_api/lio_state.py': 'notes: HarnessState.load (the new chain\'s history and by-day summary; planning context as derived)',
    'backend/cj_api/local_lio_national.py': 'notes: _read_context (every answer, planning, safety and entry read)',
    'backend/cj_api/local_lio_planning.py': 'notes: planning_texts',
    'backend/cj_api/local_lio_exploration_profile.py': 'notes: capture (the exploration profile and its plan turns)',
    'backend/cj_api/lio_plan_understanding.py': 'reads the originals ProfileContext.capture listed and noted',
    'backend/cj_api/lio_dialogue_history.py': 'notes: replies shown as text in the alternating context',
    'backend/cj_api/lio_assistant_context.py': 'reads replies (visible_replies) for the dialogue history, which notes them',
    'backend/cj_api/lio_memory_mask.py': 'reads replies for the dialogue history, which notes them',
    'backend/message/cj_message/travel_reference.py': 'the M frame reader of one original; its callers note',
}
NOT_MODEL = {
    'backend/cj_api/lio_dialogue_routes.py': 'App route (API process)',
    'backend/cj_api/lio_exploration_routes.py': 'App route (API process)',
    'backend/cj_api/lio_memory_routes.py': 'App route (API process)',
    'backend/cj_api/lio_profile_cards.py': 'profile cards shown in the App',
    'backend/cj_api/lio_v4/dispatch_permit.py': ('outbound dispatch permit & fence gate (raw_input appears only in '
                                                 'ExtractEnqueueRef field denylist; never reads or feeds text to a model)'),
    'backend/cj_api/local_lio_calendar_source.py': 'calendar compiler: quote checks against the current and cited originals',
    'backend/cj_api/local_lio_rich_source.py': 'plan trigger capture of the current original; no model inside',
    'backend/cj_api/local_lio_memory.py': ('R-0 earlier_originals: the pause and the one-time hint are decided by code, '
                                           'never handed to a model'),
    'backend/cj_api/local_memory_history.py': 'the current original for Memory history',
    'backend/draft/cj_draft/calendar_source.py': 'calendar compiler: ordinal source checks',
    'backend/memory/cj_memory/epoch_projection.py': 'Memory epoch projection',
    'backend/message/cj_message/auth_boundary.py': 'MESSAGE frame (the reads its callers make are listed)',
    'backend/message/cj_message/domain.py': 'MESSAGE routes: send, the App history pages',
    'backend/message/cj_message/erasure_history.py': 'erasure',
    'backend/message/cj_message/source.py': 'Memory extraction sources (they make items, not replies)',
    'backend/trip/cj_trip/calendar_history.py': 'calendar undo: hash check of the historical original',
    'backend/trip/cj_trip/needs_source.py': 'NEEDS source capture of the current original',
    'backend/trip/cj_trip/rich_history.py': 'rich undo: the historical original reference',
    'backend/agent/cj_agent/run_timing.py': 'timing of the current RUN',
    'backend/run/cj_run/core.py': 'RUN state of the current RUN',
    'backend/message/cj_message/erasure_headers.py': 'erasure headers (digests only)',
    'backend/message/cj_message/lio_context_given.py': 'this module (names only)',
    'backend/message/cj_message/lio_timeline.py': "the App's own chat timeline",
    'backend/message/cj_message/lio_wire.py': 'write check of the current original',
    'backend/message/cj_message/postgres.py': 'App history pages; Memory extraction sources (they make items, not replies)',
    'backend/message/cj_message/service_session.py': 'human service conversations, not Lio',
    'backend/trip/cj_trip/manual_origin.py': 'manual trip edit provenance',
}
# Every database connection factory in backend (review by R): the worker's carry the noting cursor (`instrument`).
CONNECTION_PATTERN = r"psycopg\.connect\(|ConnectionPool\(|_TimedConnection\.connect"
WORKER_CONNECTIONS = {
    'backend/cj_api/local_app.py': 'LocalDatabase: the local and test worker',
    'backend/cj_api/supabase_test_database.py': 'SupabaseTestDatabase: the Hong Kong worker (pooled and dedicated)',
}
OTHER_CONNECTIONS = {
    'backend/cj_api/local_cleanup.py': 'account cleanup',
    'backend/cj_api/supabase_cleanup.py': 'account cleanup',
    'backend/cj_api/edit_result_profile.py': 'profile activation (an operator command), no RUN',
    'backend/trace/cj_trace/view.py': 'RUN trace reader (an operator command), no RUN',
}

# What the guard looks for: reading stored originals or reply text.
READ_PATTERN = (r"raw_input|active_source_original|kind ?== ?'text_delta'|kind='text_delta'"
                r"|query_lio_message\(|\.original_message\(|parse_original\(")
# Whole areas that never build a Lio answer's model input (Opus pre-review: the guard must also see reads through the
# MESSAGE frame and Command.parse_original).
NOT_MODEL_AREAS = {
    'backend/cj_api/runtime_': 'release evaluation harness: DUT, simulator, fixtures, claims',
    'backend/cj_api/app_smoke_': 'release smoke capture',
    'backend/cleanup/': 'erasure and account cleanup',
    'backend/memory_withdrawal/': 'Memory withdrawal and erasure evidence',
    'backend/memory_jobs/': 'Memory extraction jobs (they make items, not replies)',
}
# And reading a stored original through the message repository by any id but the current message's (review by R).
STORE_PATTERN = r"\.messages\.query\((?!binding\.message_id\)|receipt\.message_id\))|\btx\.(find|history)\("
STORE_READERS = {
    'backend/message/cj_message/demo_dialogue.py': 'send idempotency of the message being sent',
    'backend/message/cj_message/domain.py': 'MESSAGE routes: send, the App history pages',
    'backend/message/cj_message/edit_reference.py': 'write checks of the current and replaced original',
    'backend/message/cj_message/erasure_history.py': 'erasure',
    'backend/message/cj_message/lio_timeline.py': "the App's own chat timeline",
    'backend/message/cj_message/source.py': 'Memory extraction sources (they make items, not replies)',
    'backend/message/cj_message/travel_reference.py': 'the M frame reader of one original; its callers note',
    'backend/message/cj_message/trip_reference.py': 'selection check of the latest Trip reference; no text to a model',
    'backend/trip/cj_trip/needs_discovery.py': 'NEEDS route: the original the request names',
    'backend/trip/cj_trip/scoped_discovery.py': 'scoped discovery route: the original the request names',
    'backend/trip/cj_trip/scoped_result_read.py': 'scoped result route: the original the request names',
}

_lock = threading.Lock()
_suspended = ContextVar('lio_context_given_suspended', default=None)   # the run_id whose originals are not noted here
_current = ContextVar('lio_context_given_run', default=None)             # the RUN the worker executes in this context
_cursors = {}
_runs = OrderedDict()
_begun = OrderedDict()   # RUNs begun whose notes were forgotten: take still knows to report them incomplete


def message_digest(message_id):
    return sha256(message_id.encode('utf-8')).hexdigest()


def _run(run_id):
    """This RUN's notes, created on first use; the oldest are forgotten past MAX_RUNS (take then reports incomplete)."""
    run = _runs.get(run_id)
    if run is None:
        run = _runs[run_id] = dict(originals=set(), replies=set(), trips=set(), drafts=set(), derived=False,
                                   failed=False, begun=False)
        while len(_runs) > MAX_RUNS:
            old, notes = _runs.popitem(last=False)
            if notes['begun']:
                _begun[old] = True
                while len(_begun) > 16 * MAX_RUNS:
                    _begun.popitem(last=False)
    else:
        _runs.move_to_end(run_id)
    return run


def begin(run_id):
    """The worker starts the RUN (CJ_LIO_MEMORY_MASK on). Notes taken before are kept: a reader that ran earlier, or an
    earlier attempt of the same RUN, only ever adds."""
    with _lock:
        _run(run_id)['begun'] = True


def note(run_id, *, originals=(), replies=()):
    """Message ids whose original text (originals) or reply text (replies) a model of this RUN was given. A reader
    called outside a RUN (run_id None) notes nothing."""
    if run_id is None:
        return
    with _lock:
        run = _run(run_id)
        if _suspended.get() != run_id:
            run['originals'].update(originals)
        run['replies'].update(replies)


def note_derived(run_id=None, *, trip=None, draft=None):
    """A model of this RUN may have been given data derived from earlier messages or Memory: a Trip, a draft, NEEDS,
    a stored profile or planning context (review condition of reminders 618). `trip=(trip_id, version)` or
    `draft=(proposal_id, basis_version)` also keeps which version, for R-1a's clearing watermark (#2665). Without
    run_id, the RUN the worker is executing in this context (`running`)."""
    run_id = _current.get() if run_id is None else run_id
    if run_id is None:
        return
    with _lock:
        run = _run(run_id)
        run['derived'] = True
        if trip is not None:
            run['trips'].add((_digest('trip', trip[0]), trip[1]))
        if draft is not None:
            run['drafts'].add((_digest('draft', draft[0]), draft[1]))


def _digest(kind, identifier):
    return sha256((kind + ':' + str(identifier)).encode('utf-8')).hexdigest()


@contextmanager
def running(run_id):
    """The worker executes this RUN here: database reads of derived data in this context note it (`observe_sql`).
    A thread started inside does not inherit it: a reader of derived data moved to a thread must run in a copied
    context (contextvars.copy_context) or call `fail`."""
    token = _current.set(run_id)
    try:
        yield
    finally:
        _current.reset(token)


# Tables whose rows carry data derived from earlier messages or Memory (Trip content, drafts, NEEDS, travel context
# actions), as a statement names them (FROM, JOIN, INTO, UPDATE; not a function such as cj_needs_fence_key). The scope
# rows and cj_travel_context (version and active only; its content is in cj_travel_context_action) carry none.
_DERIVED_TABLE = re.compile(r'(?i:\b(?:from|join|into|update))\s+(?:public\.)?'
                            r'cj_(?:trip|needs|travel)_(?!scope\b)(?!context\b)[a-z_]+\b')


def observe_sql(query, cursor):
    """Called by the noting cursor after every statement: a statement on a derived-data table that touched any row,
    inside a RUN the worker is executing, marks that RUN derived."""
    if _current.get() is None:
        return
    try:
        text = query if isinstance(query, str) else (query.decode() if isinstance(query, bytes) else str(query))
        if _DERIVED_TABLE.search(text) is None or cursor.rowcount == 0:
            return
    except Exception:
        pass       # unreadable: count it
    note_derived()


def noting_cursor(base):
    """A cursor class over `base` that reports every statement to observe_sql (installed on the worker's connections).
    Idempotent: a pooled connection is instrumented at every checkout and keeps its cursor_factory between them, so a
    base that already notes is returned as it is (never a cursor over a noting cursor)."""
    if getattr(base, '_noting', False):
        return base
    cached = _cursors.get(base)
    if cached is not None:
        return cached

    class NotingCursor(base):
        _noting = True

        def execute(self, query, params=None, **kwargs):
            result = super().execute(query, params, **kwargs)
            observe_sql(query, self)
            return result

        def executemany(self, query, params_seq, **kwargs):
            result = super().executemany(query, params_seq, **kwargs)
            observe_sql(query, self)
            return result

    NotingCursor.__name__ = 'Noting' + base.__name__
    _cursors[base] = NotingCursor
    return NotingCursor


def instrument(connection):
    """Install the noting cursor on a database connection the worker may use; returns it. Only a real psycopg
    connection has one (a test's stand-in is returned as it is)."""
    import psycopg
    if isinstance(connection, psycopg.Connection):
        connection.cursor_factory = noting_cursor(connection.cursor_factory)
    return connection


def fail(run_id):
    """A reader could not tell what it gave: this RUN gets no complete record."""
    with _lock:
        _run(run_id)['failed'] = True


@contextmanager
def suspended(run_id):
    """Originals noted inside, in this execution context and for this RUN, are not kept; the caller notes the ones it
    shows as text. Do not create an asyncio task inside: it would copy the suspension."""
    token = _suspended.set(run_id)
    try:
        yield
    finally:
        _suspended.reset(token)


def take(run_id, *, memory):
    """The effect for this RUN, and forget it. None when the worker never began it (the mask was off); an incomplete
    record when its notes were forgotten meanwhile."""
    with _lock:
        run = _runs.pop(run_id, None)
        begun = _begun.pop(run_id, False) if run is None else run['begun']
    if not begun:
        return None
    if run is None:
        run = dict(originals=(), replies=(), trips=(), drafts=(), derived=True, failed=True)
    originals = sorted(message_digest(m) for m in run['originals'])
    replies = sorted(message_digest(m) for m in run['replies'])
    trips = [dict(t=t, v=v) for t, v in sorted(run['trips'], key=str)]
    drafts = [dict(t=t, v=v) for t, v in sorted(run['drafts'], key=str)]
    complete = (not run['failed'] and len(originals) + len(replies) <= MAX_IDS
                and len(trips) + len(drafts) <= MAX_VERSIONS)
    value = dict(memory=bool(memory), originals=originals[:MAX_IDS], replies=replies[:MAX_IDS],
                 derived=bool(run['derived']), trips=trips[:MAX_VERSIONS], drafts=drafts[:MAX_VERSIONS],
                 complete=complete)
    return CONTEXT_EFFECT + json.dumps(value, separators=(',', ':'), sort_keys=True)


def clear_notes(run_id):
    """Drop noted originals, replies and versions for a built-in program turn that reads no earlier context.
    Preserves `begun`, `failed` and `derived` so fail-closed markers are never lost."""
    with _lock:
        run = _runs.get(run_id)
        if run is not None:
            run['originals'].clear()
            run['replies'].clear()
            run['trips'].clear()
            run['drafts'].clear()


def forget(run_id):
    """A RUN that ends without an answer record (planning, edit, failure)."""
    with _lock:
        _runs.pop(run_id, None)
        _begun.pop(run_id, None)


def _dump(memory, derived, originals, replies, trips, drafts, complete):
    value = dict(memory=memory, originals=originals, replies=replies,
                 derived=derived, trips=trips, drafts=drafts, complete=complete)
    return CONTEXT_EFFECT + json.dumps(value, separators=(',', ':'), sort_keys=True)


def _parsed_payload(value):
    if type(value) is not str or not value.startswith(CONTEXT_EFFECT):
        return None
    try:
        record = json.loads(value.removeprefix(CONTEXT_EFFECT))
    except ValueError:
        return None
    if (type(record) is not dict or set(record) != _KEYS or type(record['complete']) is not bool
            or type(record['memory']) is not bool or type(record['derived']) is not bool
            or any(type(record[key]) is not list for key in ('originals', 'replies', 'trips', 'drafts'))):
        return None
    return record


def incomplete_effect(value):
    """Compact `complete=false` marker preserving `memory` and `derived` when a chunked write cannot finish."""
    record = _parsed_payload(value)
    memory = False if record is None else record['memory']
    derived = False if record is None else record['derived']
    return _dump(memory, derived, [], [], [], [], False)


def split_effects(value, *, max_bytes=MAX_EFFECT_BYTES):
    """Split a `lio_context_given:` effect into disjoint index-safe chunks (each <= `max_bytes` UTF-8 bytes).
    Single records that already fit and non-matching strings are returned unchanged as `(value,)`.
    Incomplete records past `max_bytes` collapse to empty lists because readers ignore their entries anyway."""
    record = _parsed_payload(value)
    if record is None or len(value.encode('utf-8')) <= max_bytes:
        return (value,)
    memory, derived = record['memory'], record['derived']
    if record['complete'] is not True:
        return (_dump(memory, derived, [], [], [], [], False),)
    chunks = []
    bucket = dict(originals=[], replies=[], trips=[], drafts=[])
    has_item = False
    for field in ('originals', 'replies', 'trips', 'drafts'):
        for item in record[field]:
            bucket[field].append(item)
            encoded = _dump(memory, derived, bucket['originals'], bucket['replies'],
                            bucket['trips'], bucket['drafts'], True)
            if len(encoded.encode('utf-8')) <= max_bytes:
                has_item = True
                continue
            bucket[field].pop()
            if not has_item:
                return (_dump(memory, derived, [], [], [], [], False),)
            chunks.append(_dump(memory, derived, bucket['originals'], bucket['replies'],
                                bucket['trips'], bucket['drafts'], True))
            bucket = dict(originals=[], replies=[], trips=[], drafts=[])
            bucket[field].append(item)
            single = _dump(memory, derived, bucket['originals'], bucket['replies'],
                           bucket['trips'], bucket['drafts'], True)
            if len(single.encode('utf-8')) > max_bytes:
                return (_dump(memory, derived, [], [], [], [], False),)
            has_item = True
    if has_item:
        chunks.append(_dump(memory, derived, bucket['originals'], bucket['replies'],
                            bucket['trips'], bucket['drafts'], True))
    return tuple(chunks) if chunks else (_dump(memory, derived, [], [], [], [], False),)


class ContextGiven:
    __slots__ = ('memory', 'originals', 'replies', 'derived', 'trips', 'drafts')

    def __init__(self, memory, originals, replies, derived=False, trips=(), drafts=()):
        self.memory, self.originals, self.replies = memory, frozenset(originals), frozenset(replies)
        self.derived, self.trips, self.drafts = derived, frozenset(trips), frozenset(drafts)


def _versions(values):
    if type(values) is not list or len(values) > MAX_VERSIONS:
        raise ValueError
    out = []
    for value in values:
        if (type(value) is not dict or set(value) != {'t', 'v'} or type(value['t']) is not str
                or _DIGEST.fullmatch(value['t']) is None or type(value['v']) is not int):
            raise ValueError
        out.append((value['t'], value['v']))
    return out


def parse_context(value):
    """A complete record, or None for anything else (a partial record is no record)."""
    try:
        if not value.startswith(CONTEXT_EFFECT):
            return None
        record = json.loads(value.removeprefix(CONTEXT_EFFECT))
        if (set(record) != {'memory', 'originals', 'replies', 'derived', 'trips', 'drafts', 'complete'}
                or record['complete'] is not True):
            return None
        if type(record['memory']) is not bool or type(record['derived']) is not bool:
            return None
        for key in ('originals', 'replies'):
            digests = record[key]
            if (type(digests) is not list or len(digests) > MAX_IDS
                    or any(type(d) is not str or _DIGEST.fullmatch(d) is None for d in digests)):
                return None
        return ContextGiven(record['memory'], record['originals'], record['replies'], record['derived'],
                            _versions(record['trips']), _versions(record['drafts']))
    except Exception:
        return None
