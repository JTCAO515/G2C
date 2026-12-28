"""Operation writes of the journey: the traveler's App edits, Lio's proposals, confirmation and acceptance.

ADR-0014 decisions 3-6, JOURNEY@1 sections 3-6 (#2644 P4-d). Every action is one transaction under the
Trip scope lock (:meth:`Repository.transaction`): the idempotency lookup, the journey check, the code
application of the ops (:mod:`cj_trip.trip_ops`), the Trip commit through the sole commit point
``_act_in_tx``, the wishes, the proposal decision and the ``cj_trip_ops_basis`` row commit or roll back
together. Times come from the database clock.

- ``apply``: the traveler's own edit from the authenticated App route, basis ``trip-ops-user.1``.
- ``propose``: Lio's tool. Code applies the ops to the current version without committing, stores the
  resolved ops and the per-op diff in ``cj_trip_ops_proposal`` (pending, 30 minutes) and returns
  ``proposed``. Nothing about the Trip changes.
- ``confirmation``: re-applies the chosen ops on the current version and issues a ``jc1.`` reference whose
  MAC binds the scope, the proposal, the sorted op ids, the diff hash shown to the traveler, the Trip and
  NEEDS versions and an expiry. The payload starts with ``journey-confirmation-v1`` (``tc1.`` uses
  ``trip-confirmation-v1``), so neither reference is accepted as the other.
- ``accept``: checks the reference before any write, re-applies, requires the same diff hash, marks the
  proposal accepted and commits with basis ``trip-ops-confirmed.1``. A changed Trip gives ``stale``.
- ``decline`` and ``query`` (reconciliation by the original action id).

- ``undo``: the App undoes the latest Trip version, basis ``journey-undo.1`` (writer undo).

- ``view``, ``ensure`` and ``end`` serve the App routes of JOURNEY@1 sections 2, 4.0 and 4.4 (#2644 P4-e).

Trip fact ops (``set_fact``, ``fixed_item_*``) write the journey's NEEDS record under the NEEDS writer fence,
taken before the Trip scope lock (ADR-0014). While Lio holds its NEEDS revision lease that fence waits up
to the 5 second lock timeout; a lock or statement timeout raised before the commit started wrote nothing
and comes back as ``not_saved/busy`` (retry with the same id and input), never as an error.
"""
from dataclasses import dataclass, field
from datetime import timezone
import functools
from hashlib import sha256
import hmac
import json
import re
import threading

from .domain import Action, Proposal, packed
from .journey import (OPS_CONFIRMED_BASIS, OPS_USER_BASIS, UNDO_BASIS, Wish, diff_line, facts_lines, handles,
                      prompt_lines, trip_id_for)
from .structured import FieldRejected, SourceRejected, _text
from . import structured_v4
from .trip_ops import DOCUMENT_OPS, MAX_OPS, OpRejected, apply_ops, create_document
from cj_needs.domain import Command as NeedsCommand, Conflict as NeedsConflict, InvalidInput as NeedsInvalid, \
    validate_fields
from cj_needs.postgres import apply_on_cursor
from cj_strict_json import compact

DOMAIN = 'journey-confirmation-v1'
WISH_OPS = frozenset({'wish_add', 'wish_remove', 'wish_to_day'})
FACT_OPS = frozenset({'set_fact', 'fixed_item_upsert', 'fixed_item_remove'})
IMPORT_OPS = frozenset({'set_fact', 'fixed_item_upsert'})
FACT_FIELDS = frozenset({'arrival', 'departure', 'party_size', 'pace'})
_EVENT_FIELDS = frozenset({'arrival', 'departure'})
_EVENT_SUBFIELDS = ('date', 'time', 'timezone', 'place')
# (required, optional) fields of the wish ops, as trip_ops._ARGS for the Trip ops; the edit_trip schema is built
# from both tables.
WISH_ARGS = {
    'wish_add': ({'op', 'text'}, {'place', 'note'}),
    'wish_remove': ({'op', 'wish'}, set()),
    'wish_to_day': ({'op', 'wish', 'day'}, {'after_item', 'start', 'end'}),
}
# The ops Lio's propose takes (edit_trip). The NEEDS fixed items (fixed_item_upsert / fixed_item_remove) are App-only
# until they have model handles: the model cannot see their ids, so a change would add a second item (#2827).
LIO_OPS = frozenset(DOCUMENT_OPS | set(WISH_ARGS) | {'set_fact', 'create_trip'})
NEEDS_RECORD_LIMIT = 131072   # cj_needs.postgres.apply_on_cursor's cumulative record bound
CREATE = 'create_trip'
LIFETIME_SECONDS = 300
_REF = re.compile(r'jc1\.([1-9][0-9]{0,11})\.(0|[1-9][0-9]{0,11})\.(0|[1-9][0-9]{0,11})\.([0-9a-f]{64})\.([0-9a-f]{64})')
_HANDLE = re.compile(r'(d[1-9][0-9]{0,2}\.[1-9][0-9]{0,2}|w[1-9][0-9]{0,2})')
# Engine refusal -> JOURNEY@1 reason for the traveler's own edit and for a new proposal.
_REASONS = {'invalid': 'invalid', 'unsupported': 'invalid', 'unknown_item': 'invalid', 'unknown_day': 'invalid',
            'fixed': 'protected', 'overlap': 'overlap', 'order': 'order', 'not_empty': 'invalid',
            'empty_trip': 'invalid', 'too_large': 'too_large', 'place': 'place'}
# lock_not_available, query_canceled: the 5 s lock timeout or the 10 s statement timeout of Repository.transaction.
RETRYABLE_SQLSTATES = frozenset({'55P03', '57014'})


def retryable(error):
    """A lock or statement timeout raised before the commit started: the transaction wrote nothing."""
    return getattr(error, 'sqlstate', None) in RETRYABLE_SQLSTATES and not getattr(error, 'commit_possible', False)


def _app_write(method):
    """App writes answer with the request's own id (JOURNEY@1 5): a refusal raised inside the transaction (it
    rolled back, e.g. at the commit step) is ``not_saved/<reason>``; a timeout before the commit is
    ``not_saved/busy``."""
    @functools.wraps(method)
    def write(self, request):
        try:
            return method(self, request)
        except Refused as refused:
            return self._not_saved(request['client_action_id'], refused)
        except Exception as error:
            if not retryable(error):
                raise
            return WriteResult(request['client_action_id'], 'not_saved', 'busy')
    return write


class Refused(Exception):
    """The action is not saved; ``reason`` is a JOURNEY@1 reason (or ``dependency_missing``)."""

    def __init__(self, reason, index=None, detail=''):
        super().__init__(f'{reason} at op {index}: {detail}' if detail else reason)
        self.reason, self.index = reason, index


class DeviceImportConflict(Exception):
    """The journey already recorded a different device import consent action (JOURNEY@1 4.5, HTTP 409)."""


@dataclass(frozen=True)
class WriteResult:
    action_id: str
    state: str                      # proposed | saved | not_saved
    reason: str | None = None
    trip: dict | None = None        # {trip_id, version, content_sha256}
    diff: tuple = ()
    proposal_ref: str | None = None
    detail: dict = field(default_factory=dict)
    needs_version: int | None = None
    # F5-b (#2737): the feasibility check of a proposal's new Trip content (:func:`plan_feasibility`); None when
    # the proposal leaves the Trip as it is (wishes, facts, title only). Lio-side only: not on the App wire.
    feasibility: dict | None = None

    @property
    def summary(self):
        return tuple(diff_line(entry) for entry in self.diff)

    def wire(self):
        value = dict(action_id=self.action_id, state=self.state, reason=self.reason, trip=self.trip,
                     needs_version=self.needs_version, diff=list(self.diff), summary='\n'.join(self.summary))
        if self.proposal_ref is not None:
            value['proposal_ref'] = self.proposal_ref
        return value


@dataclass(frozen=True)
class Confirmation:
    confirmation: str
    expires_at: int
    diff: tuple


@dataclass
class _Plan:
    document: dict | None = None    # the new Trip content; None leaves the Trip unchanged
    wish_adds: list = field(default_factory=list)     # (wish_id, text, place, note)
    wish_removes: list = field(default_factory=list)  # wish ids
    diff: list = field(default_factory=list)
    needs_changes: dict = field(default_factory=dict)  # NEEDS fields replaced as a whole (fact ops)
    needs_base: int = 0                                 # NEEDS version the fact ops were planned on
    needs_fields: dict | None = None                    # NEEDS fields as the fact ops leave them


def _sha(value):
    return sha256(value).hexdigest()


def _op_places(ops):
    """Packed places written in a stored op list: op places, create_trip items and lodging recommendations."""
    out = set()
    for op in ops if type(ops) is list else ():
        if type(op) is not dict:
            continue
        values = [op] + [i for i in op.get('items') or () if op.get('op') == 'create_trip' and type(i) is dict]
        lodging = op.get('lodging') if op.get('op') == 'create_trip' else None
        if type(lodging) is dict:
            values += [h for h in lodging.get('recommendations') or () if type(h) is dict]
        out.update(packed(v['place']) for v in values if type(v.get('place')) is dict)
    return frozenset(out)


def _now(cur):
    cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())')
    return float(cur.fetchone()[0])


def _beijing_date(cur):
    """Today in Beijing (UTC+8, no daylight saving) by the database clock."""
    cur.execute("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Shanghai')::date")
    return cur.fetchone()[0]


# Diff kinds that never touch the Trip content, and kinds whose effect is the whole Trip (dates, day numbers).
_NO_TRIP_KINDS = frozenset(('wish_add', 'wish_remove', 'set_fact', 'fixed_item_upsert', 'fixed_item_remove',
                            'rename_trip'))
_WHOLE_TRIP_KINDS = frozenset(('add_day', 'remove_day', 'set_dates'))


def check_scope(diff):
    """``(days, items)`` to re-check after ``diff`` (cj_feasibility ``check_plan`` scope): the items it touched and
    the days they left or joined, so each new neighbour pair is checked. ``(None, None)``: the whole Trip (a day
    added or removed, new dates). ``(set(), set())``: nothing in the Trip content changed."""
    days, items = set(), set()
    for entry in diff:
        kind = entry.get('kind')
        if kind in _NO_TRIP_KINDS:
            continue
        if kind in _WHOLE_TRIP_KINDS:
            return None, None
        if kind != 'remove_item' and type(entry.get('item')) is str and kind != 'wish_to_day':
            items.add(entry['item'])
        for side in ('before', 'after'):
            where = entry.get(side)
            if type(where) is dict and type(where.get('day')) is int:
                days.add(where['day'])
    return days, items


def plan_feasibility(document, diff, *, today, facts=None, whole=False, names=None):
    """F5-b (#2737): run cj_feasibility ``check_plan`` on a proposal's new Trip content, scoped by ``diff``
    (:func:`check_scope`; ``whole``: a new Trip, check all of it), and write the traveler's notes by code (zh and
    en templates of ``plan_check_text``). A conflict is reported, never a refusal: the traveler decides. Returns
    None when nothing in the Trip content changed, ``{state: 'checked', findings, fact_keys, notes: {zh, en}}``,
    or ``{state: 'unchecked', error}`` when the check itself failed (the proposal is kept either way).
    """
    from cj_feasibility.plan_check import check_plan
    from cj_feasibility.plan_check_text import model_lines, traveler_lines
    days, items = (None, None) if whole else check_scope(diff)
    if days is not None and not days and not items:
        return None
    try:
        result = check_plan(document, today=today, facts=facts, days=frozenset(days or ()) or None,
                            items=frozenset(items or ()) or None)
        notes = dict(zh=traveler_lines(result, document, 'zh'), en=traveler_lines(result, document, 'en'))
    except Exception as error:   # the proposal still stands; the traveler is told it was not checked
        return dict(state='unchecked', error=type(error).__name__)
    check = dict(state='checked', findings=result.findings, fact_keys=result.fact_keys, notes=notes)
    if names is not None:
        # Prompt handles for existing items, input positions for new items.
        labels = {item: handle for handle, item in names.items()}
        for index, entry in enumerate(diff):
            if entry['kind'] == 'replace_item':
                labels[entry['item']] = labels[entry['replaced']]
            elif entry['kind'] == 'add_item':
                op = entry['op']
                labels[entry['item']] = f'items[{index}]' if whole and op == 0 else f'ops[{op}]'
        check['model_lines'] = model_lines(result, labels.get)
    return check


def _repair_targets(check):
    if check is None or check['state'] != 'checked':
        return None
    return {item for f in check['findings'] if f.level == 'conflict' for item in f.item_ids}


def _proposal_id(scope, action_id, targets):
    """Bind the opaque reference to the initial conflict scope, including a checked empty scope.

    A replay may see different cards. The immutable proposal row must still prove which items were
    in conflict before we let a correction through. Existing references remain valid for lookup and
    confirmation, but an unbound legacy proposal cannot authorize a new same-run repair.
    """
    if targets is None:
        return 'p-' + _sha(f'{scope}\x00{action_id}'.encode())[:32]
    return 'p-' + _sha(packed(['journey-proposal-v2', scope, action_id, sorted(targets)]))[:32]


def _repair_scope(original, diff, targets, revised):
    """Keep the other operations intact. Compare resolved targets, not handles or newly seeded ids."""
    targets = targets | {entry['replaced'] for entry in diff if entry['kind'] == 'replace_item'
                         and entry['item'] in targets}
    item_ops = {'move_item', 'replace_item', 'set_time', 'remove_item'}

    def local(op):
        return op['op'] in item_ops and op['item'] in targets

    # New items have no prompt handle. Bind them by their original operation (create_trip: spec index).
    added = {entry['op'] for entry in diff if entry['kind'] == 'add_item' and entry['item'] in targets}
    for index, old in enumerate(original):
        if index >= len(revised):
            raise Refused('out_of_scope', index)
        new = revised[index]
        if packed(old) == packed(new) or (local(old) and local(new) and old['item'] == new['item']):
            continue
        if index in added and old['op'] == new['op'] == 'add_item':
            continue
        if index in added and old['op'] == new['op'] == 'wish_to_day':
            if all(old.get(key) == new.get(key) for key in ('wish', 'day', 'after_item')):
                continue
        if index in added and old['op'] == new['op'] == CREATE:
            ids = [entry['item'] for entry in diff if entry['op'] == index]
            if (len(new['items']) == len(ids) and packed(dict(new, items=old['items'])) == packed(old)
                    and all(item in targets or packed(a) == packed(b)
                            for item, a, b in zip(ids, old['items'], new['items']))):
                continue
        raise Refused('out_of_scope', index)
    for index in range(len(original), len(revised)):
        if not local(revised[index]):
            raise Refused('out_of_scope', index)


def _optional_text(value, limit, index, name):
    if value is None:
        return None
    try:
        _text(value, limit)
    except ValueError:
        raise Refused('invalid', index, name) from None
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise Refused('invalid', index, name)
    return value


@dataclass(frozen=True)
class _PromptVisibility:
    """ADR-0014 §8: the historical snapshot and diffs are immutable, permission to show them is not."""
    removed: set
    current: dict
    current_proposals: set
    visible_placements: set
    removed_placements: set

    @staticmethod
    def fields(then, current):
        # Keep the segment's known values for ordinary edits, never for observations now unset.
        visible = {}
        for key in FACT_FIELDS & then.keys() & current.keys():
            old, now = then[key], current[key]
            if key in ('arrival', 'departure'):
                visible[key] = {k: value for k, value in old.items() if now[k]['state'] == 'known'}
            elif now['state'] == 'known':
                visible[key] = old
        visible['fixed_items'] = [item for item in then.get('fixed_items', ())
                                  if item in current.get('fixed_items', ())]
        return visible

    def diff(self, entries, *, proposal_id):
        # The wish and its paired add_item share an op. Only a saved, still-visible Trip item can survive.
        hidden = {e['op'] for e in entries if e['kind'] in WISH_OPS and e['item'] in self.removed}
        shown = []
        for entry in entries:
            kind = entry['kind']
            if entry['op'] in hidden:
                if proposal_id is not None or kind != 'add_item' or entry['item'] not in self.visible_placements:
                    continue
            if entry.get('item') in self.removed_placements:
                continue
            if entry.get('replaced') in self.removed_placements:
                entry = dict(entry, before=None)
            if kind == 'set_fact':
                current = self.current.get(entry['item'])
                if proposal_id is not None:
                    # An old proposal can repeat a deleted value even when its before-state is empty again.
                    if proposal_id not in self.current_proposals or entry['before'] != current:
                        continue
                elif entry['after'] != current:
                    continue
            if kind in ('fixed_item_remove', 'fixed_item_upsert') and entry['after'] not in self.current.get('fixed_items', ()):
                continue
            shown.append(entry)
        return shown


class JourneyOps:
    """Operation writes for one Trip scope; ``store`` is the :class:`cj_trip.journey.JourneyStore`."""

    def __init__(self, store, *, key, verify_place=None, lifetime_seconds=LIFETIME_SECONDS, needs_scope=None,
                 lio_ops=LIO_OPS, plan_facts=None):
        if type(key) is not bytes or len(key) < 32:
            raise ValueError('dedicated confirmation key required')
        if type(lifetime_seconds) is not int or not 1 <= lifetime_seconds <= 600:
            raise ValueError('bounded confirmation lifetime required')
        self.store, self.repository, self.scope = store, store.repository, store.scope
        self.confirm = store.repository.confirm
        self._key, self.verify_place, self.lifetime = key, verify_place, lifetime_seconds
        # NEEDS scope of the journey's trip facts (``needs_scope_for(message_scope)``); without it fact ops
        # are refused as invalid.
        if needs_scope is not None and (type(needs_scope) is not str or not needs_scope):
            raise ValueError('NEEDS scope string required')
        self.needs_scope = needs_scope
        # The ops :meth:`propose` takes (#2827). The default leaves out the NEEDS fixed items, which have no model
        # handles yet; the engine still plans them (the App's apply, and a caller that passes them explicitly).
        if not isinstance(lio_ops, frozenset) or not lio_ops <= LIO_OPS | FACT_OPS:
            raise ValueError('Lio ops must be a subset of the journey ops')
        self.lio_ops = lio_ops
        # F5-b: ``(topic, subject) -> FactValues | None`` for the feasibility check (F-1 cards, wired by the
        # caller); None: every fact-based check of a proposal is "not verified".
        self.plan_facts = plan_facts
        self._fenced = threading.local()   # the cursor holding the NEEDS fence, per thread

    # ================================================================== public actions
    @_app_write
    def apply(self, request):
        """The traveler's own edit (authenticated App route): ``{client_action_id, journey_id, trip_id,
        expected_version, ops}``; ``expected_needs_version`` only with fact ops (P4-d2)."""
        action_id = self._app_id(request, {'client_action_id', 'journey_id', 'trip_id', 'expected_version', 'ops'},
                                 {'expected_needs_version'})
        request_sha = self._request_sha('apply', request)
        facts = _has_facts(request['ops'])
        with self.repository.transaction(before_lock=self._fence if facts and self.needs_scope else None) as cur:
            previous = self._previous(cur, action_id, request_sha)
            if previous is not None:
                return previous
            try:
                journey = self._journey(cur, request['journey_id'])
                trip, document = self._trip(cur, journey)
                if request['trip_id'] != journey.trip_id or request['expected_version'] != (trip[1] if trip else 0):
                    raise Refused('version')
                if facts != ('expected_needs_version' in request):
                    raise Refused('invalid', None, 'expected_needs_version goes with trip fact ops, and only with them')
                plan = self._plan(cur, journey, document, request['ops'], action_id=action_id)
                if facts and (type(request['expected_needs_version']) is not int
                              or request['expected_needs_version'] != plan.needs_base):
                    raise Refused('version', None, 'trip facts changed')
            except Refused as refused:
                return self._not_saved(action_id, refused)
            committed, needs_version = self._commit(cur, journey, trip, plan, action_id=action_id, basis=OPS_USER_BASIS,
                                                    ops=request['ops'], request_sha=request_sha)
            return WriteResult(action_id, 'saved', trip=committed, diff=tuple(plan.diff), needs_version=needs_version)

    def propose(self, *, run_id, n, ops, message_scope, handles_as_of=None, action_id=None, require_shown_trip=False):
        """Lio's ``edit_trip``: a pending proposal; the Trip does not change. Handles (``d1.2``, ``w1``) in
        ``item``, ``after_item``, ``items`` and ``wish`` are resolved here; the model never sees ids.

        ``handles_as_of``: the instant of the snapshot the model was shown (``read_snapshot(as_of=...)``);
        handles are numbered on that snapshot. A handle whose item or wish is gone from the current journey
        gives ``stale``. Omitted: the current snapshot. A retry of the same action id is checked first and
        resolved the same way (omitted: on the snapshot at the time the proposal was stored).

        A second call while this run's first proposal is pending may only correct its conflicting items.
        Existing action ids still replay before the repair check.

        Only the ops in ``lio_ops`` are taken (#2827): any other (the NEEDS fixed items by default) is refused as
        ``invalid`` at its index before anything else is read, so the same id with such an op is ``invalid`` even
        if a proposal was stored under it, and ``invalid`` comes before ``journey`` or ``id_reused``.

        ``action_id``: the caller's own idempotency id (``trip-ops-`` and up to 119 of ``A-Za-z0-9_.:-``), e.g.
        the new chain's write key; omitted: ``trip-ops-<run_id>-<n>``. ``run_id`` is still recorded.
        """
        if action_id is None:
            action_id = f'trip-ops-{run_id}-{n}'
        elif type(action_id) is not str or not re.fullmatch(r'trip-ops-[A-Za-z0-9_.:-]{1,119}', action_id):
            raise ValueError('Lio action ids start with trip-ops-')
        if type(n) is not int or n < 1 or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,100}', str(run_id)):
            raise ValueError('run id and a positive call number required')
        for index, op in enumerate(ops if type(ops) is list else ()):   # #2827: only the ops the tool offers
            if type(op) is dict and type(op.get('op')) is str and op['op'] not in self.lio_ops:
                return self._not_saved(action_id, Refused('invalid', index, f"{op['op']} is not a Lio op"))
        with self.repository.transaction() as cur:
            cur.execute('SELECT proposal_id,ops_sha256,diff,journey_id,created_at,trip_id,base_version '
                        'FROM cj_trip_ops_proposal WHERE scope=%s AND lio_action_id=%s', (self.scope, action_id))
            row = cur.fetchone()
            journey = self.store.active_in(cur) if row is None else self.store.journey_in(cur, row[3])
            if journey is None:
                return WriteResult(action_id, 'not_saved', 'journey')
            # Under the same scope lock as INSERT, even a handle-free edit must belong to the displayed journey.
            if row is None and require_shown_trip and (
                    handles_as_of is None or journey.created_at > handles_as_of or journey.trip_id is None):
                return WriteResult(action_id, 'not_saved', 'stale')
            try:
                as_of = row[4] if row is not None and handles_as_of is None else handles_as_of
                resolved, names = self._resolve(cur, journey, ops, as_of, check_current=row is None)
            except Refused as refused:
                return self._not_saved(action_id, refused)
            ops_bytes = packed(resolved)
            if row is not None:
                if row[1] != _sha(ops_bytes):
                    return WriteResult(action_id, 'not_saved', 'id_reused')
                diff = tuple(json.loads(bytes(row[2])))
                return WriteResult(action_id, 'proposed', diff=diff, proposal_ref=row[0],
                                   feasibility=self._replayed_feasibility(cur, journey, row[5], row[6], resolved,
                                                                           diff, action_id, names))
            try:
                trip, document = self._trip(cur, journey)
                plan = self._plan(cur, journey, document, resolved, action_id=action_id)
                self._guard_repair(cur, journey, trip, str(run_id), message_scope, resolved)
            except Refused as refused:
                return self._not_saved(action_id, refused)
            check = self._feasibility(cur, document, plan.document, plan.diff, names)
            proposal_id = _proposal_id(self.scope, action_id, _repair_targets(check))
            cur.execute('INSERT INTO cj_trip_ops_proposal(scope,proposal_id,journey_id,trip_id,base_version,base_sha256,'
                        'base_needs_version,ops,ops_sha256,diff,message_scope,run_id,lio_action_id,status) '
                        'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                        (self.scope, proposal_id, journey.journey_id, journey.trip_id, trip[1] if trip else 0,
                         _sha(trip[2]) if trip else None, self._needs(cur, journey)[0], ops_bytes, _sha(ops_bytes),
                         packed(plan.diff),
                         message_scope, str(run_id), action_id, 'pending'))
            self.store.touch_in(cur, journey.journey_id)
            return WriteResult(action_id, 'proposed', diff=tuple(plan.diff), proposal_ref=proposal_id,
                               feasibility=check)

    def _guard_repair(self, cur, journey, trip, run_id, message_scope, revised):
        """A second edit_trip after a conflict in this run is a repair. Never trust a model-supplied scope.
        Replay the original pending proposal under the Trip lock, before inserting the new proposal.
        """
        cur.execute('SELECT trip_id,base_version,ops,diff,lio_action_id,proposal_id FROM cj_trip_ops_proposal '
                    'WHERE scope=%s AND journey_id=%s AND message_scope=%s AND run_id=%s '
                    "AND status='pending' AND expires_at>clock_timestamp() ORDER BY created_at,proposal_id LIMIT 1",
                    (self.scope, journey.journey_id, message_scope, run_id))
        row = cur.fetchone()
        if row is None:
            return
        trip_id, version, ops, diff, action_id, proposal_id = row
        original, diff = json.loads(bytes(ops)), json.loads(bytes(diff))
        check = self._replayed_feasibility(cur, journey, trip_id, version, original, diff, action_id)
        if check is None:
            return
        targets = _repair_targets(check)
        if targets is None:
            raise Refused('stale')
        if _proposal_id(self.scope, action_id, targets) != proposal_id:
            raise Refused('out_of_scope')
        if targets:
            if version != (trip[1] if trip else 0):
                raise Refused('stale')
            _repair_scope(original, diff, targets, revised)

    def _feasibility(self, cur, before, after, diff, names=None):
        """F5-b: check the proposal's new Trip content (``after``) on what it changed; None when it changes none."""
        if after is None:
            return None
        return plan_feasibility(after, diff, today=_beijing_date(cur), facts=self.plan_facts, whole=before is None,
                                names=names)

    def _replayed_feasibility(self, cur, journey, trip_id, base_version, resolved, diff, action_id, names=None):
        """A retried proposal gets the same check: its ops planned again on the Trip version it was based on (the
        engine is seeded by the action id, so the content is the stored proposal's). Unchecked when that
        version or the plan is no longer available (e.g. a wish it moved has since gone)."""
        if not any(entry.get('kind') not in _NO_TRIP_KINDS for entry in diff):
            return None
        base = None
        if base_version:
            content = self._content_at(cur, trip_id, base_version)
            if content is None:
                return dict(state='unchecked')
            base = json.loads(content)
        try:
            plan = self._plan(cur, journey, base, resolved, action_id=action_id)
        except Refused:
            return dict(state='unchecked')
        return self._feasibility(cur, base, plan.document, plan.diff, names)

    @_app_write
    def undo(self, request):
        """Undo the latest Trip version (App): ``{client_action_id, journey_id, trip_id, expected_version,
        content_sha256}``. Commits the previous version's bytes with basis ``journey-undo.1`` (writer undo,
        ADR-0012 decision 5). Not version 1; not a version whose action also changed wishes or NEEDS."""
        action_id = self._app_id(request, {'client_action_id', 'journey_id', 'trip_id', 'expected_version',
                                           'content_sha256'})
        commit_id = 'jundo-' + _sha(f'{self.scope}\x00{action_id}'.encode())[:32]
        with self.repository.transaction() as cur:
            previous = self.repository._receipt(cur, action_id)
            replayed = self.store.journey_in(cur, request['journey_id']) if previous is not None else None
            if previous is not None:
                receipt = previous[0]
                if replayed is None or replayed.trip_id != receipt.trip_id:
                    return WriteResult(action_id, 'not_saved', 'id_reused')
                cur.execute('SELECT trip_id,expected_version FROM cj_trip_proposal WHERE scope=%s AND proposal_id=%s',
                            (self.scope, receipt.proposal_id))
                if (receipt.proposal_id != commit_id or cur.fetchone() != (request['trip_id'], request['expected_version'])
                        or self._content_sha_at(cur, request['trip_id'], request['expected_version'])
                        != request['content_sha256']):
                    return WriteResult(action_id, 'not_saved', 'id_reused')
                return WriteResult(action_id, 'saved', trip=dict(
                    trip_id=receipt.trip_id, version=receipt.committed_version,
                    content_sha256=self._content_sha_at(cur, receipt.trip_id, receipt.committed_version)))
            if self._previous(cur, action_id, '') is not None:   # any other use of this id is a reuse
                return WriteResult(action_id, 'not_saved', 'id_reused')
            try:
                journey = self._journey(cur, request['journey_id'])
                trip, _document = self._trip(cur, journey)
                if (trip is None or request['trip_id'] != journey.trip_id or request['expected_version'] != trip[1]
                        or request['content_sha256'] != _sha(trip[2])):
                    raise Refused('version')
                if trip[1] < 2:
                    raise Refused('undo_unavailable', None, 'version 1 cannot be undone')
                # Only a version this journey's own edit or accepted proposal made, with Trip ops only: not the
                # adoption copy, not an undo (no redo, ADR-0012), not a version that also changed wishes or facts.
                cur.execute('SELECT diff FROM cj_trip_ops_basis WHERE scope=%s AND trip_id=%s AND trip_version=%s',
                            (self.scope, trip[0], trip[1]))
                row = cur.fetchone()
                if row is None:
                    raise Refused('undo_unavailable', None, 'the latest version was not an edit of this journey')
                if any(entry.get('kind') in WISH_OPS | FACT_OPS for entry in json.loads(bytes(row[0]))):
                    raise Refused('undo_unavailable', None, 'the latest version also changed wishes or trip facts')
                content = self._content_at(cur, trip[0], trip[1] - 1)
                if content is None:
                    raise Refused('undo_unavailable', None, 'previous version unavailable')
            except Refused as refused:
                return self._not_saved(action_id, refused)
            proposal = Proposal(commit_id, trip[0], trip[1], UNDO_BASIS, int(_now(cur)) + 300, content)
            digest = self.repository._publish_in_tx(cur, proposal)
            self.confirm.expect(self.scope, commit_id, UNDO_BASIS, content)
            try:
                receipt, _ = self.repository._act_in_tx(cur, Action(action_id, 'accept', commit_id, digest, 'journey-undo'))
            finally:
                self.confirm.forget(self.scope, commit_id)
            self.store.touch_in(cur, journey.journey_id)
            return WriteResult(action_id, 'saved', trip=dict(trip_id=trip[0], version=receipt.committed_version,
                                                             content_sha256=_sha(content)))

    def _content_at(self, cur, trip_id, version):
        cur.execute("SELECT p.content FROM cj_trip_receipt r JOIN cj_trip_proposal p ON (p.scope,p.proposal_id)="
                    "(r.scope,r.proposal_id) WHERE r.scope=%s AND r.trip_id=%s AND r.kind='accept' "
                    "AND r.committed_version=%s", (self.scope, trip_id, version))
        row = cur.fetchone()
        return bytes(row[0]) if row else None

    def _content_sha_at(self, cur, trip_id, version):
        content = self._content_at(cur, trip_id, version)
        return _sha(content) if content is not None else None

    def confirmation(self, journey_id, proposal_ref, op_ids=None):
        """Issue a ``jc1.`` reference for the chosen ops of a pending proposal, with the diff to show."""
        with self.repository.transaction() as cur:
            journey = self._journey(cur, journey_id)
            proposal = self._pending(cur, journey, proposal_ref)
            chosen = self._chosen(proposal, op_ids)
            trip, document = self._trip(cur, journey)
            plan = self._replan(cur, journey, document, proposal, chosen)
            diff = plan.diff
            now = _now(cur)
            expires_at = int(min(proposal['expires_at'], now + self.lifetime))
            if expires_at <= now:
                raise Refused('expired')
            # With fact ops, bind the NEEDS version the diff was computed on (one read).
            needs_version = plan.needs_base if plan.needs_fields is not None else self._needs(cur, journey)[0]
            version, diff_sha = trip[1] if trip else 0, _sha(packed(diff))
            mac = self._mac(proposal['proposal_id'], chosen, diff_sha, version, needs_version, expires_at)
            return Confirmation(f'jc1.{expires_at}.{version}.{needs_version}.{diff_sha}.{mac}', expires_at, tuple(diff))

    @_app_write
    def accept(self, request):
        """Accept the chosen ops of a proposal with the traveler's ``jc1.`` reference: ``{client_action_id,
        journey_id, proposal_ref, op_ids, confirmation}``."""
        action_id = self._app_id(request, {'client_action_id', 'journey_id', 'proposal_ref', 'op_ids', 'confirmation'})
        request_sha = self._request_sha('accept', request)
        # The proposal's ops are read inside the transaction, so the NEEDS fence is taken whenever this
        # account has trip facts configured (it precedes the scope lock, ADR-0014).
        with self.repository.transaction(before_lock=self._fence if self.needs_scope else None) as cur:
            previous = self._previous(cur, action_id, request_sha)
            if previous is not None:
                return previous
            try:
                journey = self._journey(cur, request['journey_id'])
                proposal = self._pending(cur, journey, request['proposal_ref'])
                chosen = self._chosen(proposal, request['op_ids'])
                bound, bound_needs = self._check_reference(cur, proposal, chosen, request['confirmation'])
                trip, document = self._trip(cur, journey)
                plan = self._replan(cur, journey, document, proposal, chosen)
                if _sha(packed(plan.diff)) != bound:
                    raise Refused('stale', None, 'the change differs from what was confirmed')
                current_needs = plan.needs_base if plan.needs_fields is not None else self._needs(cur, journey)[0]
                if current_needs != bound_needs:
                    raise Refused('stale', None, 'trip facts changed since the confirmation')
                ops = [proposal['ops'][k] for k in chosen]
            except Refused as refused:
                return self._not_saved(action_id, refused)
            cur.execute("UPDATE cj_trip_ops_proposal SET status='accepted',decided_action_id=%s WHERE scope=%s "
                        "AND proposal_id=%s AND status='pending'", (action_id, self.scope, proposal['proposal_id']))
            if cur.rowcount != 1:
                return WriteResult(action_id, 'not_saved', 'already_decided')
            committed, needs_version = self._commit(cur, journey, trip, plan, action_id=action_id,
                                                    basis=OPS_CONFIRMED_BASIS, ops=ops, request_sha=request_sha,
                                                    proposal_id=proposal['proposal_id'])
            return WriteResult(action_id, 'saved', trip=committed, diff=tuple(plan.diff), needs_version=needs_version)

    @_app_write
    def decline(self, request):
        """Decline a pending proposal: ``{client_action_id, journey_id, proposal_ref}``."""
        action_id = self._app_id(request, {'client_action_id', 'journey_id', 'proposal_ref'})
        request_sha = self._request_sha('decline', request)
        with self.repository.transaction() as cur:
            previous = self._previous(cur, action_id, request_sha, decline_of=request['proposal_ref'])
            if previous is not None:
                return previous
            try:
                journey = self._journey(cur, request['journey_id'])
                proposal = self._pending(cur, journey, request['proposal_ref'])
            except Refused as refused:
                return self._not_saved(action_id, refused)
            cur.execute("UPDATE cj_trip_ops_proposal SET status='declined',decided_action_id=%s WHERE scope=%s "
                        "AND proposal_id=%s AND status='pending'", (action_id, self.scope, proposal['proposal_id']))
            return WriteResult(action_id, 'saved')

    def query(self, action_id):
        """Reconcile by the original action id; None when no action with that id was saved or proposed."""
        with self.repository.transaction() as cur:
            found = self._previous(cur, action_id, None)
            if found is None:
                cur.execute('SELECT 1 FROM cj_journey WHERE scope=%s AND ended_action_id=%s', (self.scope, action_id))
                if cur.fetchone() is not None:   # an App end (4.4)
                    found = WriteResult(action_id, 'saved')
            if found is None:
                cur.execute('SELECT device_import_at FROM cj_journey WHERE scope=%s AND device_import_action_id=%s',
                            (self.scope, action_id))
                row = cur.fetchone()
                if row is not None:   # a consent-only record written through JourneyStore.record_device_import (4.5)
                    found = self._with_import_time(WriteResult(action_id, 'saved'), row[0])
            return found

    @_app_write
    def device_import(self, request):
        """``POST /v1/journey/device-import`` (4.5): ``{client_action_id, journey_id, consent, ops}`` with
        ``expected_needs_version`` iff ``ops`` is non-empty.

        Updates ``cj_journey.device_import_action_id`` in the same transaction as the NEEDS import and the
        ``cj_trip_ops_basis`` row (matching :meth:`JourneyStore.record_device_import` and trigger ``cj_journey_order``
        without opening a second connection that would deadlock on the scope lock or split consent from the import).
        """
        action_id = self._app_id(request, {'client_action_id', 'journey_id', 'consent', 'ops'},
                                 {'expected_needs_version'})
        if type(request['journey_id']) is not str:
            raise ValueError('journey id required')
        if type(request['consent']) is not bool or request['consent'] is not True:
            raise ValueError('explicit consent required')
        ops = request['ops']
        if type(ops) is not list or len(ops) > MAX_OPS:
            raise ValueError('bounded ops list required')
        has_ops = bool(ops)
        for index, op in enumerate(ops):
            if type(op) is not dict or op.get('op') not in IMPORT_OPS:
                return self._not_saved(action_id, Refused(
                    'invalid', index, 'device import only accepts set_fact and fixed_item_upsert'))
        if has_ops != ('expected_needs_version' in request):
            return self._not_saved(action_id, Refused(
                'invalid', None, 'expected_needs_version goes with imported ops, and only with them'))
        if has_ops and type(request['expected_needs_version']) is not int:
            return self._not_saved(action_id, Refused('invalid', None, 'expected_needs_version must be an integer'))
        request_sha = self._request_sha('device_import', request)
        with self.repository.transaction(before_lock=self._fence if has_ops and self.needs_scope else None) as cur:
            previous = self._previous(cur, action_id, request_sha)
            if previous is not None:
                if previous.state == 'saved':
                    stored = self.store.journey_in(cur, request['journey_id'])
                    if stored is not None and stored.device_import_action_id == action_id:
                        return self._with_import_time(previous, stored.device_import_at)
                    return WriteResult(action_id, 'not_saved', 'id_reused')
                if (previous.state == 'not_saved' and previous.reason == 'id_reused' and not has_ops
                        and self._consent_only_match(cur, request['journey_id'], action_id)):
                    stored = self.store.journey_in(cur, request['journey_id'])
                    return self._with_import_time(WriteResult(action_id, 'saved'), stored.device_import_at)
                return previous
            try:
                journey = self._journey(cur, request['journey_id'])
                if journey.device_import_action_id is not None:
                    raise DeviceImportConflict('device import consent already recorded')
                if has_ops:
                    plan = self._plan(cur, journey, None, ops, action_id=action_id,
                                      preserve_existing_on_missing=True)
                    if request['expected_needs_version'] != plan.needs_base:
                        raise Refused('version', None, 'trip facts changed')
                else:
                    plan = _Plan()
            except Refused as refused:
                return self._not_saved(action_id, refused)
            # Write-once consent slot (0068 cj_journey_order stamps device_import_at with clock_timestamp()).
            cur.execute('UPDATE cj_journey SET device_import_action_id=%s WHERE scope=%s AND journey_id=%s',
                        (action_id, self.scope, journey.journey_id))
            _committed, needs_version = self._commit(cur, journey, None, plan, action_id=action_id,
                                                     basis=OPS_USER_BASIS, ops=ops, request_sha=request_sha)
            updated = self.store.journey_in(cur, journey.journey_id)
            return self._with_import_time(
                WriteResult(action_id, 'saved', diff=tuple(plan.diff), needs_version=needs_version),
                updated.device_import_at)

    @staticmethod
    def _with_import_time(result, imported_at):
        if imported_at is None:
            return result
        return WriteResult(result.action_id, result.state, result.reason, result.trip, result.diff,
                           result.proposal_ref, dict(result.detail, device_import_at=_iso(imported_at)),
                           result.needs_version, result.feasibility)

    def _consent_only_match(self, cur, journey_id, action_id):
        """True only when ``action_id`` exists solely as ``cj_journey.device_import_action_id`` on ``journey_id``."""
        stored = self.store.journey_in(cur, journey_id)
        if stored is None or stored.device_import_action_id != action_id:
            return False
        cur.execute('SELECT 1 FROM cj_trip_ops_basis WHERE scope=%s AND action_id=%s '
                    'UNION ALL SELECT 1 FROM cj_trip_ops_proposal WHERE scope=%s AND %s IN (lio_action_id,decided_action_id) '
                    'UNION ALL SELECT 1 FROM cj_journey WHERE scope=%s AND %s IN (ended_action_id,created_action_id) '
                    'UNION ALL SELECT 1 FROM cj_trip_receipt WHERE scope=%s AND action_id=%s',
                    (self.scope, action_id) * 4)
        return cur.fetchone() is None

    def prompt_file(self, *, as_of=None):
        """Section 4 of the new chain's prompt (``TurnState.trip``): ``(saved, preview, version)``.

        Read in one transaction as of ``as_of`` (the start of the chat segment, database clock; None: now), so
        the lines stay the same except for removals (ADR-0014 §8): the Trip version, wishes and pending proposals then
        (:meth:`JourneyStore.snapshot_in`) and the trip facts of the NEEDS revision recorded by then. Unknown
        facts are written as unknown; no internal id appears. ``version`` is the Trip version or None.
        """
        with self.repository.transaction() as cur:
            journey = self.store.active_in(cur)
            if journey is not None and as_of is not None:
                cur.execute('SELECT %s::timestamptz < created_at FROM cj_journey WHERE scope=%s AND journey_id=%s',
                            (as_of, self.scope, journey.journey_id))
                if cur.fetchone()[0]:
                    journey = None
            if journey is None:
                saved, preview = prompt_lines(None)
                return saved, preview, None
            snapshot = self.store.snapshot_in(cur, journey, as_of)
            visible = self._visibility(cur, journey)
            fields = self._needs_at(cur, journey, as_of, visible)
        saved, preview = prompt_lines(snapshot, facts_lines(fields), visible=visible)
        return saved, preview, snapshot.trip.version if snapshot.trip is not None else None

    def prompt_basis(self, *, as_of=None):
        """P08: Section 4 snapshot paired with its effective handle timestamp ``(saved, preview, version, effective_as_of)``.

        Starts from ``as_of`` (the stretch start). If a formal journey was created/adopted after ``as_of``,
        or the active journey's Trip version (including None -> v1, v1 -> v2, or withdrawal) or wish list
        advanced past ``as_of``, refreshes to the current committed snapshot in the same transaction and
        returns the concrete DB clock timestamp ``effective_as_of`` so read prompts and structured ``edit_trip``
        handles stay bound to the newly added/replaced item IDs while still rejecting stale versions committed
        after this read.
        """
        with self.repository.transaction() as cur:
            journey = self.store.active_in(cur)
            if journey is None:
                saved, preview = prompt_lines(None)
                return saved, preview, None, as_of
            effective = as_of
            if as_of is not None:
                cur.execute('SELECT %s::timestamptz < created_at, clock_timestamp() '
                            'FROM cj_journey WHERE scope=%s AND journey_id=%s',
                            (as_of, self.scope, journey.journey_id))
                created_after, db_now = cur.fetchone()
                if created_after:
                    effective = db_now
                else:
                    snap_then = self.store.snapshot_in(cur, journey, as_of)
                    snap_now = self.store.snapshot_in(cur, journey, None)
                    then_trip = (snap_then.trip.trip_id, snap_then.trip.version) if snap_then.trip is not None else None
                    now_trip = (snap_now.trip.trip_id, snap_now.trip.version) if snap_now.trip is not None else None
                    then_wish_ids = {w.wish_id for w in snap_then.wishes}
                    added_wish = any(w.wish_id not in then_wish_ids for w in snap_now.wishes)
                    if then_trip != now_trip or added_wish:
                        effective = db_now
            snapshot = self.store.snapshot_in(cur, journey, effective)
            visible = self._visibility(cur, journey)
            fields = self._needs_at(cur, journey, effective, visible)
        saved, preview = prompt_lines(snapshot, facts_lines(fields), visible=visible)
        return saved, preview, (snapshot.trip.version if snapshot.trip is not None else None), effective

    def _visibility(self, cur, journey):
        cur.execute('SELECT wish_id,removed_action_id FROM cj_journey_wish '
                    'WHERE scope=%s AND journey_id=%s AND removed_at IS NOT NULL', (self.scope, journey.journey_id))
        removed = dict(cur.fetchall())
        # Follow only the actions that removed wishes. The same action can also add unrelated items.
        placements = set()
        if removed and journey.trip_id is not None:
            actions = list(set(removed.values()))
            cur.execute('SELECT diff FROM cj_trip_ops_basis WHERE scope=%s AND journey_id=%s AND trip_id=%s '
                        'AND action_id=ANY(%s)', (self.scope, journey.journey_id, journey.trip_id, actions))
            for raw, in cur:
                entries = json.loads(bytes(raw))
                placed = {e['op'] for e in entries if e['kind'] == 'wish_to_day'}
                placements.update(e['item'] for e in entries if e['kind'] == 'add_item' and e['op'] in placed)
        trip = self.store.trip_at(cur, journey, None) if placements else None
        items = {item['id'] for item in json.loads(trip.content)['items']} if trip is not None else set()
        version, fields = self._needs(cur, journey)
        cur.execute('SELECT proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND journey_id=%s '
                    'AND base_needs_version=%s', (self.scope, journey.journey_id, version))
        return _PromptVisibility(set(removed), fields, {row[0] for row in cur.fetchall()},
                                 placements & items, placements - items)

    def changes_since(self, since):
        return self.store.changes_since(since, visibility=self._visibility)

    def _needs_at(self, cur, journey, as_of, visible):
        """The journey's NEEDS fields as recorded at ``as_of`` (None: now); {} without a NEEDS scope or record."""
        if as_of is None or not visible.current:
            return visible.current
        cur.execute('SELECT content FROM cj_needs_revision WHERE scope=%s AND needs_id=%s AND recorded_at<=%s '
                    'ORDER BY version DESC LIMIT 1', (self.needs_scope, journey.needs_id, as_of))
        row = cur.fetchone()
        if row is None:
            return {}
        fields = json.loads(bytes(row[0]))
        # A clear followed by a refill must not resurrect the original in the cached segment.
        cur.execute('SELECT content FROM cj_needs_revision WHERE scope=%s AND needs_id=%s AND recorded_at>%s',
                    (self.needs_scope, journey.needs_id, as_of))
        for content, in cur:
            fields = visible.fields(fields, json.loads(bytes(content)))
        return visible.fields(fields, visible.current)

    def view(self):
        """``GET /v1/journey`` (JOURNEY@1 2): the active journey, read in one transaction."""
        with self.repository.transaction() as cur:
            journey = self.store.active_in(cur)
            if journey is None:
                return dict(version='journey.1', journey=None, trip=None, facts=None, wishes=[], proposals=[])
            snapshot = self.store.snapshot_in(cur, journey)
            needs_version, fields = self._needs(cur, journey)
        return journey_wire(snapshot, needs_version, fields)

    def view_history(self, journey_id):
        """``GET /v1/journey/history/{journey_id}`` (JOURNEY@1 2.1, P11/R09): read-only snapshot of an
        ended journey belonging to the caller's scope, with zero side effects.

        Returns ``None`` when no ended journey with ``journey_id`` exists in this scope (another account's
        journey under RLS, a missing id, or a still-active journey), so the route responds ``404 unknown_journey``
        without leaking cross-account existence or mutating any active journey.
        """
        if type(journey_id) is not str or not re.fullmatch(r'j-[A-Za-z0-9_-]{1,126}', journey_id):
            raise ValueError('journey id required')
        with self.repository.transaction() as cur:
            journey = self.store.journey_in(cur, journey_id)
            if journey is None or journey.state != 'ended':
                return None
            trip = self.store.trip_at(cur, journey, None)
            document, origins = None, {}
            if trip is not None:
                document = json.loads(trip.content)
                cur.execute('SELECT item_id,origin FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s '
                            'AND trip_version=%s', (self.scope, trip.trip_id, trip.version))
                recorded = dict(cur.fetchall())
                origins = {item['id']: recorded.get(item['id'], 'user') for item in document['items']}
            wishes = self.store.wishes_at(cur, journey, None)
            needs_version, fields = self._needs(cur, journey)
        from .journey import Snapshot
        snapshot = Snapshot(journey, trip, document, origins, wishes, ())
        return journey_history_wire(snapshot, needs_version, fields)

    def ensure(self, *, adopt_trip_id=None):
        """``POST /v1/journey/ensure`` (4.0): the active journey, created by the traveler when there is none
        (origin ``user``; ``adopted`` when ``adopt_trip_id`` can be adopted, else a plain journey)."""
        self.store.ensure(origin='user', adopt_trip_id=adopt_trip_id)
        return self.view()

    @_app_write
    def end(self, request):
        """``POST /v1/journey/end`` (4.4): ``{client_action_id, journey_id}``. The same id again returns the
        saved end; an id another write entry already used is ``id_reused`` (not a unique-key error)."""
        action_id = self._app_id(request, {'client_action_id', 'journey_id'})
        if type(request['journey_id']) is not str:
            raise ValueError('journey id required')
        with self.repository.transaction() as cur:
            journey = self.store.journey_in(cur, request['journey_id'])
            if (journey is not None and journey.state == 'ended' and journey.ended_action_id == action_id
                    and journey.ended_reason == 'user_ended'):
                return WriteResult(action_id, 'saved')
            if self._previous(cur, action_id, '') is not None:   # any other use of this id is a reuse
                return WriteResult(action_id, 'not_saved', 'id_reused')
            if journey is None or journey.state != 'active':
                return WriteResult(action_id, 'not_saved', 'journey')
            self.store.end_in(cur, journey.journey_id, 'user_ended', action_id)
            return WriteResult(action_id, 'saved')

    # ================================================================== checks
    def _app_id(self, request, required, optional=frozenset()):
        if type(request) is not dict or not required <= set(request) <= required | set(optional):
            raise ValueError('exact request fields required')
        action_id = request['client_action_id']
        if type(action_id) is not str or not re.fullmatch(r'app-[A-Za-z0-9_.:-]{1,124}', action_id):
            raise ValueError('App action ids start with app-')
        return action_id

    def _request_sha(self, entry, request):
        body = dict(request)
        if 'op_ids' in body and body['op_ids'] is not None:
            body['op_ids'] = sorted(body['op_ids']) if type(body['op_ids']) is list else body['op_ids']
        return _sha(packed([entry, body]))

    def _journey(self, cur, journey_id):
        journey = self.store.active_in(cur)
        if journey is None or journey.journey_id != journey_id:
            raise Refused('journey')
        return journey

    def _trip(self, cur, journey):
        """(trip_id, version, content) and the parsed document of the journey's Trip, or (None, None)."""
        if journey.trip_id is None:
            return None, None
        cur.execute('SELECT version,content FROM cj_trip_record WHERE scope=%s AND trip_id=%s', (self.scope, journey.trip_id))
        row = cur.fetchone()
        cur.execute('SELECT 1 FROM cj_trip_withdrawal WHERE scope=%s AND trip_id=%s', (self.scope, journey.trip_id))
        if row is None or cur.fetchone() is not None:
            raise Refused('stale', None, 'journey Trip unavailable')
        content = bytes(row[1])
        return (journey.trip_id, row[0], content), json.loads(content)

    def _wishes(self, cur, journey):
        cur.execute('SELECT wish_id,text,place,note,origin,added_at FROM cj_journey_wish WHERE scope=%s AND journey_id=%s '
                    'AND removed_at IS NULL ORDER BY added_at,wish_id', (self.scope, journey.journey_id))
        return [Wish(r[0], r[1], json.loads(bytes(r[2])) if r[2] is not None else None, r[3], r[4], r[5])
                for r in cur.fetchall()]

    def _pending(self, cur, journey, proposal_ref):
        if type(proposal_ref) is not str or not re.fullmatch(r'p-[0-9a-f]{32}', proposal_ref):
            raise Refused('unknown_proposal')
        cur.execute('SELECT proposal_id,journey_id,trip_id,base_version,ops,diff,status,lio_action_id,'
                    'EXTRACT(EPOCH FROM expires_at),expires_at<=clock_timestamp() FROM cj_trip_ops_proposal '
                    'WHERE scope=%s AND proposal_id=%s', (self.scope, proposal_ref))
        row = cur.fetchone()
        if row is None or row[1] != journey.journey_id:
            raise Refused('unknown_proposal')
        if row[6] != 'pending':
            raise Refused('already_decided')
        if row[9]:
            raise Refused('expired')
        return dict(proposal_id=row[0], trip_id=row[2], base_version=row[3], ops=json.loads(bytes(row[4])),
                    diff=json.loads(bytes(row[5])), lio_action_id=row[7], expires_at=float(row[8]))

    def _chosen(self, proposal, op_ids):
        count = len(proposal['ops'])
        if op_ids is None:
            return list(range(count))
        if (type(op_ids) is not list or not op_ids or len(set(op_ids)) != len(op_ids)
                or not all(type(k) is int and 0 <= k < count for k in op_ids)):
            raise Refused('invalid', None, 'op_ids')
        chosen = sorted(op_ids)
        needs = depends_on(proposal['ops'], proposal['diff'])
        for k in chosen:
            if not needs[k] <= set(chosen):
                raise Refused('dependency_missing', k)
        return chosen

    def _mac(self, proposal_id, chosen, diff_sha, version, needs_version, expires_at):
        payload = packed([DOMAIN, self.scope, proposal_id, list(chosen), diff_sha, version, needs_version, expires_at])
        return hmac.new(self._key, payload, sha256).hexdigest()

    def _check_reference(self, cur, proposal, chosen, reference):
        """All jc1 checks, before any write; returns the bound diff hash and NEEDS version."""
        match = _REF.fullmatch(reference) if type(reference) is str else None
        if match is None:
            raise Refused('confirmation')
        expires_at, version, needs_version, diff_sha = int(match[1]), int(match[2]), int(match[3]), match[4]
        expected = self._mac(proposal['proposal_id'], chosen, diff_sha, version, needs_version, expires_at)
        if not hmac.compare_digest(match[5], expected):
            raise Refused('confirmation')
        if not _now(cur) < expires_at <= proposal['expires_at']:
            raise Refused('confirmation', None, 'confirmation expired')
        return diff_sha, needs_version

    def _previous(self, cur, action_id, request_sha, *, decline_of=None):
        """The saved or proposed result of ``action_id`` (``request_sha`` None: reconciliation, any entry);
        ``not_saved/id_reused`` when the same id came with another input or through another entry."""
        cur.execute('SELECT request_sha256,trip_id,trip_version,diff FROM cj_trip_ops_basis WHERE scope=%s AND action_id=%s',
                    (self.scope, action_id))
        row = cur.fetchone()
        if row is not None:
            if request_sha is not None and row[0] != request_sha:
                return WriteResult(action_id, 'not_saved', 'id_reused')
            trip = None
            if row[1] is not None:
                cur.execute('SELECT p.content FROM cj_trip_receipt r JOIN cj_trip_proposal p ON p.scope=r.scope '
                            'AND p.proposal_id=r.proposal_id WHERE r.scope=%s AND r.action_id=%s', (self.scope, action_id))
                trip = dict(trip_id=row[1], version=row[2], content_sha256=_sha(bytes(cur.fetchone()[0])))
            return WriteResult(action_id, 'saved', trip=trip, diff=tuple(json.loads(bytes(row[3]))),
                               needs_version=self._needs_version_of(cur, action_id))
        cur.execute("SELECT proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND decided_action_id=%s "
                    "AND status='declined'", (self.scope, action_id))
        row = cur.fetchone()
        if row is not None:
            if request_sha is None or decline_of == row[0]:
                return WriteResult(action_id, 'saved')
            return WriteResult(action_id, 'not_saved', 'id_reused')
        cur.execute('SELECT proposal_id,diff,status FROM cj_trip_ops_proposal WHERE scope=%s AND lio_action_id=%s',
                    (self.scope, action_id))
        row = cur.fetchone()
        if row is not None:
            if request_sha is not None:
                return WriteResult(action_id, 'not_saved', 'id_reused')
            return WriteResult(action_id, 'proposed', diff=tuple(json.loads(bytes(row[1]))), proposal_ref=row[0],
                               detail=dict(status=row[2]))
        if request_sha is None:
            cur.execute("SELECT r.trip_id,r.committed_version,p.content FROM cj_trip_receipt r JOIN cj_trip_proposal p "
                        "ON (p.scope,p.proposal_id)=(r.scope,r.proposal_id) WHERE r.scope=%s AND r.action_id=%s "
                        "AND p.basis_version=%s", (self.scope, action_id, UNDO_BASIS))
            row = cur.fetchone()
            if row is not None:   # a journey undo: reconciled by its receipt (JOURNEY@1 4.3)
                return WriteResult(action_id, 'saved', trip=dict(trip_id=row[0], version=row[1],
                                                                 content_sha256=_sha(bytes(row[2]))))
        cur.execute('SELECT 1 FROM cj_journey WHERE scope=%s AND %s IN (ended_action_id,created_action_id,'
                    'device_import_action_id) UNION ALL SELECT 1 FROM cj_trip_receipt WHERE scope=%s AND action_id=%s',
                    (self.scope, action_id, self.scope, action_id))
        if cur.fetchone() is not None:
            return WriteResult(action_id, 'not_saved', 'id_reused') if request_sha is not None else None
        return None

    def _not_saved(self, action_id, refused):
        return WriteResult(action_id, 'not_saved', refused.reason, detail=dict(index=refused.index))

    # ================================================================== planning
    def _resolve(self, cur, journey, ops, as_of=None, *, check_current=True):
        """Return resolved ops and the shown mapping of handles to ids (items ``d<day>.<k>``, wishes ``w<k>``), numbered on the snapshot at
        ``as_of`` (None: now); anything else is refused. ``check_current``: every resolved id must still be in
        the current journey, else ``stale``."""
        if type(ops) is not list or not 1 <= len(ops) <= MAX_OPS:
            raise Refused('invalid', None, f'1..{MAX_OPS} ops required')
        shown = self.store.snapshot_in(cur, journey, as_of)
        names = handles(shown)
        if check_current and as_of is not None:
            current = self.store.snapshot_in(cur, journey)
            present = set(handles(current).values())
        else:
            present = None

        def one(index, value):
            if type(value) is not str or not _HANDLE.fullmatch(value) or value not in names:
                raise Refused('invalid', index, f'unknown handle {value!r}')
            return names[value]
        resolved = []
        for index, op in enumerate(ops):
            if type(op) is not dict:
                raise Refused('invalid', index, 'op object required')
            op = json.loads(packed(op))
            if type(op.get('op')) is not str:
                raise Refused('invalid', index, 'op name required')
            if op['op'] in FACT_OPS:   # facts name NEEDS fields and fixed item ids, never handles
                resolved.append(op)
                continue
            for key in ('item', 'wish'):
                if key in op:
                    op[key] = one(index, op[key])
            if op.get('after_item') is not None:
                op['after_item'] = one(index, op['after_item'])
            if type(op.get('items')) is list and op.get('op') == 'reorder_day':
                op['items'] = [one(index, h) for h in op['items']]
            if present is not None:
                named = [op.get(k) for k in ('item', 'wish', 'after_item')] + list(
                    op['items'] if op.get('op') == 'reorder_day' and type(op.get('items')) is list else ())
                if any(type(x) is str and x not in present for x in named):
                    raise Refused('stale', index, 'the shown item or wish is no longer in the journey')
            resolved.append(op)
        return resolved, names

    def _replan(self, cur, journey, document, proposal, chosen):
        """The chosen ops re-applied to the current version (a plan whose diff is indexed like the proposal);
        any refusal is ``stale``."""
        if journey.trip_id != proposal['trip_id'] and proposal['trip_id'] is not None:
            raise Refused('stale')
        ops = [proposal['ops'][k] for k in chosen]
        try:
            plan = self._plan(cur, journey, document, ops, action_id=proposal['lio_action_id'], indices=chosen,
                              held=_op_places(proposal['ops']))
        except Refused as refused:
            raise Refused('stale', None if refused.index is None else chosen[refused.index], refused.reason) from None
        plan.diff = [dict(entry, op=chosen[entry['op']]) for entry in plan.diff]
        return plan

    def _plan(self, cur, journey, document, ops, *, action_id, indices=None, held=frozenset(),
              preserve_existing_on_missing=False):
        """Apply ``ops`` by code: Trip ops through the engine (one atomic call), wishes here. Refused on error."""
        if type(ops) is not list or not 1 <= len(ops) <= MAX_OPS:
            raise Refused('invalid', None, f'1..{MAX_OPS} ops required')
        plan = _Plan()
        present = {wish.wish_id: wish for wish in self._wishes(cur, journey)}
        verify = self._place_verifier(present, document, held)
        engine, origin_of = [], []   # engine ops and the request index of each
        wish_entries = []
        for index, op in enumerate(ops):
            if type(op) is not dict or type(op.get('op')) is not str:
                raise Refused('invalid', index, 'op object required')
            kind = op['op']
            if kind in FACT_OPS:
                self._fact(cur, journey, plan, index, op,
                           preserve_existing_on_missing=preserve_existing_on_missing)
                continue
            if kind == CREATE:
                if index != 0 or document is not None or journey.trip_id is not None:
                    raise Refused('invalid', index, 'create_trip only first, and only before the journey has a Trip')
                try:
                    created = create_document(op, verify_place=verify)
                except OpRejected as error:
                    raise Refused(_REASONS[error.code], index, error.detail) from None
                document = created.document
                plan.diff.extend(created.diff)
                continue
            if kind == 'wish_add':
                need, extra = WISH_ARGS[kind]
                if not need <= set(op) <= need | extra:
                    raise Refused('invalid', index, 'exact wish_add fields required')
                text = _optional_text(op['text'], 200, index, 'text')
                if text is None:
                    raise Refused('invalid', index, 'text')
                place = op.get('place')
                if place is not None:
                    place = self._wish_place(place, index, verify)
                # Same wish id whether the op is accepted alone or with the others: the proposal's op index.
                origin_index = indices[index] if indices is not None else index
                wish_id = 'w-' + _sha(f'{self.scope}\x00{action_id}\x00{origin_index}'.encode())[:32]
                present[wish_id] = Wish(wish_id, text, place, _optional_text(op.get('note'), 1000, index, 'note'),
                                        'user', None)
                plan.wish_adds.append((wish_id, text, place, present[wish_id].note))
                wish_entries.append(dict(op=index, kind='wish_add', item=wish_id, before=None,
                                         after=dict(wish=wish_id, text=text, day=None)))
                continue
            if kind in ('wish_remove', 'wish_to_day'):
                need, extra = WISH_ARGS[kind]
                if not need <= set(op) <= need | extra:
                    raise Refused('invalid', index, f'exact {kind} fields required')
                wish = present.pop(op['wish'], None) if type(op['wish']) is str else None
                if wish is None:
                    raise Refused('invalid', index, 'unknown wish')
                if wish.wish_id in {w[0] for w in plan.wish_adds}:
                    plan.wish_adds = [w for w in plan.wish_adds if w[0] != wish.wish_id]
                else:
                    plan.wish_removes.append(wish.wish_id)
                before = dict(wish=wish.wish_id, text=wish.text, day=None)
                if kind == 'wish_remove':
                    wish_entries.append(dict(op=index, kind=kind, item=wish.wish_id, before=before, after=None))
                    continue
                if document is None:
                    raise Refused('invalid', index, 'the journey has no Trip yet')
                add = dict(op='add_item', day=op['day'], text=wish.text)
                for key in ('after_item', 'start', 'end'):
                    if op.get(key) is not None:
                        add[key] = op[key]
                if wish.place is not None:
                    add['place'] = wish.place
                if wish.note is not None:
                    add['note'] = wish.note
                engine.append(add)
                origin_of.append(index)
                wish_entries.append(dict(op=index, kind=kind, item=wish.wish_id, before=before,
                                         after=dict(wish=wish.wish_id, text=wish.text, day=op['day'])))
                continue
            if document is None:
                raise Refused('invalid', index, 'the journey has no Trip yet')
            engine.append(op)
            origin_of.append(index)
        if engine:
            try:
                applied = apply_ops(document, engine, verify_place=verify, seed=action_id)
            except OpRejected as error:
                index = None if error.index is None else origin_of[error.index]
                raise Refused(_REASONS[error.code], index, error.detail) from None
            document = applied.document
            plan.diff.extend(dict(entry, op=origin_of[entry['op']]) for entry in applied.diff)
        plan.diff.extend(wish_entries)
        plan.diff.sort(key=lambda entry: entry['op'])   # stable: engine entries keep their order per op
        plan.document = document if (engine or any(op.get('op') == CREATE for op in ops if type(op) is dict)) else None
        self._mark(cur, journey, plan)
        if plan.needs_changes:
            self._check_facts(plan)
        return plan

    # ================================================================== trip facts (NEEDS)
    def _fence(self, cur):
        """NEEDS writer fence, before the Trip scope lock (cj_needs.runtime order)."""
        cur.execute("SELECT set_config('cj.needs_runtime_abi','NEEDS-MANUAL-RUNTIME@1',true)")
        cur.execute('SELECT pg_catalog.pg_advisory_xact_lock(public.cj_needs_fence_key(%s))', (self.needs_scope,))
        cur.execute('INSERT INTO cj_needs_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (self.needs_scope,))
        self._fenced.cur = cur

    def _needs(self, cur, journey):
        """(version, fields) of the journey's NEEDS record; (0, {}) when none or no NEEDS scope."""
        if self.needs_scope is None:
            return 0, {}
        cur.execute('SELECT version,content FROM cj_needs_record WHERE scope=%s AND needs_id=%s',
                    (self.needs_scope, journey.needs_id))
        row = cur.fetchone()
        return (row[0], json.loads(bytes(row[1]))) if row else (0, {})

    def _needs_version_of(self, cur, action_id):
        if self.needs_scope is None:
            return None
        cur.execute("SELECT version FROM cj_needs_revision WHERE scope=%s AND operation='manual_patch' AND action_id=%s",
                    (self.needs_scope, self._needs_action(action_id)))
        row = cur.fetchone()
        return row[0] if row else None

    def _needs_action(self, action_id):
        """The NEEDS revision id of a journey action: derived, so it fits NEEDS ids and never meets an id of
        another NEEDS writer."""
        return 'journey-' + _sha(f'{self.scope}\x00{action_id}'.encode())[:40]

    def _fact(self, cur, journey, plan, index, op, *, preserve_existing_on_missing=False):
        """Plan one fact op on the NEEDS fields with subfield delta merge for events (T04).

        For event fields (`arrival`, `departure`), strictly distinguishes:
        - omitted subfield ("not provided"): preserves the existing subfield (or defaults to `missing`);
        - explicit `{"state": "missing"}`: clears the subfield (except additive `device_import`, which
          never wipes an already non-missing server subfield with a `missing` placeholder);
        - explicit `{"state": "unknown"}` / `uncertain` / `known`: sets the subfield as specified.
        """
        if self.needs_scope is None:
            raise Refused('invalid', index, 'trip facts are not available here')
        if plan.needs_fields is None:
            plan.needs_base, plan.needs_fields = self._needs(cur, journey)
        fields = plan.needs_fields
        kind = op['op']
        try:
            if kind == 'set_fact':
                if set(op) != {'op', 'field', 'value'} or op['field'] not in FACT_FIELDS:
                    raise Refused('invalid', index, 'set_fact needs field (arrival, departure, party_size, pace) and value')
                field_name = op['field']
                raw_value = op['value']
                before = fields.get(field_name)
                if field_name in _EVENT_FIELDS:
                    if (type(raw_value) is not dict or not raw_value
                            or not set(raw_value) <= set(_EVENT_SUBFIELDS)):
                        raise Refused('invalid', index,
                                      'event set_fact value must be a non-empty object of date/time/timezone/place')
                    merged = {}
                    for sub in _EVENT_SUBFIELDS:
                        existing_sub = before.get(sub) if isinstance(before, dict) and sub in before else None
                        if sub in raw_value:
                            incoming_sub = raw_value[sub]
                            if (preserve_existing_on_missing
                                    and incoming_sub == {'state': 'missing'}
                                    and isinstance(existing_sub, dict)
                                    and existing_sub.get('state') != 'missing'):
                                merged[sub] = json.loads(packed(existing_sub))
                            else:
                                merged[sub] = json.loads(packed(incoming_sub))
                        else:
                            merged[sub] = (json.loads(packed(existing_sub))
                                           if isinstance(existing_sub, dict)
                                           else {'state': 'missing'})
                    validate_fields({field_name: merged})
                    fields[field_name] = plan.needs_changes[field_name] = merged
                    plan.diff.append(dict(op=index, kind=kind, item=field_name, before=before, after=merged))
                    return
                validate_fields({field_name: raw_value})
                merged_obs = json.loads(packed(raw_value))
                if (preserve_existing_on_missing
                        and merged_obs == {'state': 'missing'}
                        and isinstance(before, dict)
                        and before.get('state') != 'missing'):
                    merged_obs = json.loads(packed(before))
                fields[field_name] = plan.needs_changes[field_name] = merged_obs
                plan.diff.append(dict(op=index, kind=kind, item=field_name, before=before, after=merged_obs))
                return
            items = [dict(x) for x in fields.get('fixed_items', [])]
            if kind == 'fixed_item_upsert':
                if set(op) != {'op', 'item'}:
                    raise Refused('invalid', index, 'fixed_item_upsert needs item')
                validate_fields({'fixed_items': [op['item']]})
                item = json.loads(packed(op['item']))
                before = next((x for x in items if x['item_id'] == item['item_id']), None)
                items = [item if x['item_id'] == item['item_id'] else x for x in items] if before else items + [item]
                after = item
            else:
                if set(op) != {'op', 'item_id'} or type(op['item_id']) is not str:
                    raise Refused('invalid', index, 'fixed_item_remove needs item_id')
                before = next((x for x in items if x['item_id'] == op['item_id']), None)
                if before is None:
                    raise Refused('invalid', index, 'unknown fixed item')
                items = [x for x in items if x['item_id'] != op['item_id']]
                after = None
            validate_fields({'fixed_items': items})
            fields['fixed_items'] = plan.needs_changes['fixed_items'] = items
            plan.diff.append(dict(op=index, kind=kind, item=(after or before)['item_id'], before=before, after=after))
        except NeedsInvalid as error:
            raise Refused('invalid', index, f'trip fact: {error}') from None

    @staticmethod
    def _check_facts(plan):
        """The merged NEEDS record must pass what apply_on_cursor checks at commit (complete validation,
        size), so a bad fact is refused as invalid at planning, never raised at commit."""
        try:
            validate_fields(plan.needs_fields, complete=True)
        except NeedsInvalid as error:
            raise Refused('invalid', None, f'trip fact: {error}') from None
        if len(compact(plan.needs_fields)) > NEEDS_RECORD_LIMIT:
            raise Refused('too_large', None, 'trip facts too large')

    def _place_verifier(self, wishes, document, held=frozenset()):
        """``verify_place`` for one plan. A place the journey already holds (a wish's place, a Trip item's place)
        passes as it is, byte for byte: it came in through this check, or through the Trip's own validated sources
        (an adopted or legacy-pipeline Trip, checked by ``structured_v4`` when it was saved). So does a place of the
        stored proposal being confirmed or accepted (``held``: verified by Lio's verifier when it was proposed, the
        ops bound by ``ops_sha256``), so the traveler's App, which has no provider records, can accept it. Any
        other place that claims provenance must pass the caller's ``verify_place`` (Lio: the run's own provider
        observations, :func:`journey_places.observed_place_verifier`) with exactly ``True``."""
        held = set(held) | {packed(wish.place) for wish in wishes.values() if wish.place is not None}
        if document is not None:
            held.update(packed(item['place']) for item in document['items'] if type(item.get('place')) is dict)

        def verify(place):
            return packed(place) in held or (self.verify_place is not None and self.verify_place(place) is True)
        return verify

    def _wish_place(self, place, index, verify):
        try:
            structured_v4._place(place)
        except (FieldRejected, SourceRejected, ValueError, KeyError, TypeError):
            raise Refused('place', index, 'exact rich place required') from None
        claims = place['state'] == 'matched' or place.get('source') is not None or place.get('name_en_source') is not None
        if claims and not verify(json.loads(packed(place))):
            raise Refused('place', index, 'place provenance needs verification')
        return json.loads(packed(place))

    def _mark(self, cur, journey, plan):
        """Mark each diff entry that touches a point the traveler set (origin user) or brings back a removed
        place (tombstone of the journey Trip, or of its adoption source up to the adopted version)."""
        user, dead_ids, dead_places = set(), set(), set()
        if journey.trip_id is not None:
            cur.execute('SELECT version FROM cj_trip_record WHERE scope=%s AND trip_id=%s', (self.scope, journey.trip_id))
            version = cur.fetchone()[0]
            cur.execute("SELECT item_id FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s AND trip_version=%s "
                        "AND origin='user'", (self.scope, journey.trip_id, version))
            user = {r[0] for r in cur.fetchall()}
            cur.execute('SELECT item_id,amap_id FROM cj_trip_item_tombstone WHERE scope=%s AND trip_id=%s',
                        (self.scope, journey.trip_id))
            rows = cur.fetchall()
        else:
            rows = []
        if journey.adopted_trip_id is not None:
            cur.execute('SELECT item_id,amap_id FROM cj_trip_item_tombstone WHERE scope=%s AND trip_id=%s AND trip_version<=%s',
                        (self.scope, journey.adopted_trip_id, journey.adopted_trip_version))
            rows += cur.fetchall()
        for item_id, amap_id in rows:
            (dead_places if amap_id else dead_ids).add(amap_id or item_id)
        items = {item['id']: item for item in (plan.document or {}).get('items', ())}
        for entry in plan.diff:
            marks = []
            touched = entry.get('replaced') or entry.get('item')
            if entry.get('before') is not None and entry['kind'] not in WISH_OPS | FACT_OPS and touched in user:
                marks.append('user')
            new = items.get(entry.get('item')) if entry['kind'] in ('add_item', 'replace_item') else None
            if new is not None:
                place = new.get('place') or {}
                if place.get('amap_id') in dead_places or new['id'] in dead_ids:
                    marks.append('tombstone')
            if entry['kind'] in ('wish_add', 'wish_to_day'):
                wish_place = None
                for wish_id, _text_, place, _note in plan.wish_adds:
                    if wish_id == entry['item']:
                        wish_place = place
                if wish_place and wish_place.get('amap_id') in dead_places:
                    marks.append('tombstone')
            entry['marks'] = marks

    # ================================================================== commit
    def _commit(self, cur, journey, trip, plan, *, action_id, basis, ops, request_sha, proposal_id=None):
        committed = None
        if plan.document is not None:
            content = packed(plan.document)
            trip_id = journey.trip_id or trip_id_for(journey.journey_id)
            expected = trip[1] if trip else 0
            commit_id = 'jop-' + _sha(f'{self.scope}\x00{action_id}'.encode())[:32]
            proposal = Proposal(commit_id, trip_id, expected, basis, int(_now(cur)) + 300, content)
            digest = self.repository._publish_in_tx(cur, proposal)
            self.confirm.expect(self.scope, commit_id, basis, content)
            try:
                receipt, _ = self.repository._act_in_tx(cur, Action(action_id, 'accept', commit_id, digest, 'journey-ops'))
            finally:
                self.confirm.forget(self.scope, commit_id)
            if journey.trip_id is None:
                cur.execute('UPDATE cj_journey SET trip_id=%s WHERE scope=%s AND journey_id=%s',
                            (trip_id, self.scope, journey.journey_id))
            committed = dict(trip_id=trip_id, version=receipt.committed_version, content_sha256=_sha(content))
        for wish_id, text, place, note in plan.wish_adds:
            cur.execute('INSERT INTO cj_journey_wish(scope,journey_id,wish_id,text,place,note,origin,added_action_id) '
                        'VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
                        (self.scope, journey.journey_id, wish_id, text, packed(place) if place is not None else None,
                         note, 'user', action_id))
        for wish_id in plan.wish_removes:
            cur.execute('UPDATE cj_journey_wish SET removed_action_id=%s WHERE scope=%s AND journey_id=%s AND wish_id=%s '
                        'AND removed_action_id IS NULL', (action_id, self.scope, journey.journey_id, wish_id))
            if cur.rowcount != 1:
                raise Refused('stale', None, 'wish already removed')
        # NEEDS before the basis row: the action row is the last write (ADR-0014 decision 4).
        needs_version = None
        if plan.needs_changes:
            if getattr(self._fenced, 'cur', None) is not cur:
                raise RuntimeError('trip facts are written only under the NEEDS fence')
            command = NeedsCommand(compact(dict(
                action_id=self._needs_action(action_id), needs_id=journey.needs_id, expected_version=plan.needs_base,
                source=dict(kind='manual', text=f'Journey {basis} {action_id}'), changes=plan.needs_changes)))
            try:
                needs_version = apply_on_cursor(cur, self.needs_scope, command).version
            except NeedsConflict:
                raise Refused('version', None, 'trip facts changed') from None
        ops_bytes = packed(ops)
        cur.execute('INSERT INTO cj_trip_ops_basis(scope,action_id,journey_id,basis,proposal_id,trip_id,trip_version,'
                    'request_sha256,ops,ops_sha256,diff) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (self.scope, action_id, journey.journey_id, basis, proposal_id,
                     committed['trip_id'] if committed else None, committed['version'] if committed else None,
                     request_sha, ops_bytes, _sha(ops_bytes), packed(plan.diff)))
        self.store.touch_in(cur, journey.journey_id)
        return committed, needs_version


def _iso(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if value is not None else None


def journey_wire(snapshot, needs_version, fields):
    """JOURNEY@1 section 2 for a :class:`cj_trip.journey.Snapshot` and the journey's NEEDS record."""
    journey = snapshot.journey
    trip = None
    if snapshot.trip is not None:
        trip = dict(trip_id=snapshot.trip.trip_id, version=snapshot.trip.version,
                    content_sha256=_sha(snapshot.trip.content), content=snapshot.document, origins=snapshot.origins)
    proposals = []
    for proposal in snapshot.proposals:
        needs = depends_on(proposal.ops, proposal.diff)
        proposals.append(dict(
            proposal_ref=proposal.proposal_id, base_version=proposal.base_version, expires_at=_iso(proposal.expires_at),
            summary='\n'.join(diff_line(entry) for entry in proposal.diff),
            ops=[dict(op=index, diff=[entry for entry in proposal.diff if entry.get('op') == index],
                      depends_on=sorted(needs[index])) for index in range(len(proposal.ops))]))
    return dict(
        version='journey.1',
        journey=dict(journey_id=journey.journey_id, state=journey.state, origin=journey.origin,
                     created_at=_iso(journey.created_at), last_active_at=_iso(journey.last_active_at),
                     adopted_from=None if journey.adopted_trip_id is None else dict(
                         trip_id=journey.adopted_trip_id, version=journey.adopted_trip_version)),
        trip=trip,
        facts=dict(needs_version=needs_version, fields=fields),
        wishes=[dict(wish_id=w.wish_id, text=w.text, place=w.place, note=w.note, origin=w.origin,
                     added_at=_iso(w.added_at)) for w in snapshot.wishes],
        proposals=proposals)


def journey_history_wire(snapshot, needs_version, fields):
    """JOURNEY@1 section 2.1: read-only wire projection of an ended journey (no actionable proposals)."""
    payload = journey_wire(snapshot, needs_version, fields)
    journey = snapshot.journey
    payload['journey'] = dict(
        payload['journey'],
        ended_at=_iso(journey.ended_at),
        ended_reason=journey.ended_reason,
        read_only=True,
    )
    payload['proposals'] = []
    return payload


def _has_facts(ops):
    return type(ops) is list and any(type(op) is dict and type(op.get('op')) is str and op['op'] in FACT_OPS
                                     for op in ops)


def depends_on(ops, diff):
    """For each op, the earlier ops of the same list it needs: it names an item or wish they create."""
    created = {}
    for entry in diff:
        if entry.get('kind') in ('add_item', 'wish_add') or (entry.get('kind') == 'replace_item'):
            created.setdefault(entry['item'], entry['op'])
    needs = []
    for index, op in enumerate(ops):
        names = [op.get(k) for k in ('item', 'after_item', 'wish')] + list(op.get('items') or ())
        needs.append({created[n] for n in names if type(n) is str and created.get(n, index) < index})
    return needs
