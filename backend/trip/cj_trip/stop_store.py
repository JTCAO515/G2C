"""Protected preparation for STOP-REPLACEMENT-V1. No registration, signing or Trip changes.

Only original native4 plans whose history can be held are supported. A caller
cannot substitute a snapshot from the client for the selected source. Returning
a candidate from this module never grants permission to save or undo it.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json

from cj_feasibility.trip_time_v3 import evaluate
from cj_message.lio_plan_needs import lio_needs_id
from cj_message.needs_binding import needs_scope_for

from .autosave import _origins_at, refuse_withdrawn
from .calendar_conversion import fixed_date_conflicts, source_window_conflicts
from .confirmation import ConfirmationSigner
from .domain import Action, CommitUnknown, Conflict, Denied, Receipt, Trip, identifier, packed
from .lio_history import TripHead, _revision
from .needs_edit_store import NeedsEdits
from .needs_lineage import current_origin
from .place_selection import PLAN_SOURCE
from .planning_context import TripContext
from .rich_history import history_sources, protect_fixed
from .rich_source import capture
from .stop_replacement import BASIS, Pending, check_choice, manual_change, pending_review, preparation
from .structured_v4 import calendar_validation_view, parse, validate_candidate


def _hash(raw):
    return sha256(raw).hexdigest()


def _candidate(repo, cur, request, trip, origin, snapshot, profile, expires_at):
    from cj_draft.lio_calendar import needs_projection

    source = json.loads(origin['source'])
    needs, _ = snapshot.records()
    protected = frozenset(x['item_id'] for x in needs.fields.get('fixed_items', ()))
    previous = json.loads(origin['proposed'])
    item = request['item_id']
    intent = next((x for x in previous['fixed_items'] if x['item_id'] == item), None)
    # An old proposed intent has no booking or lock evidence. Eligibility still
    # requires an explicit unlocked Trip slot and exclusion from real fixed NEEDS.
    if (
        intent is None
        or intent['kind'] != 'intent'
        or intent['booking_status'] != {'state': 'unknown'}
        or intent['locked'] != {'state': 'unknown'}
    ):
        raise Denied('unsupported original intent')
    original = parse(trip.content)
    original_profile = source['planning_profile']

    def bound(records):
        return capture(
            packed(dict(source['rich_source'], records=records)),
            expected_original=original_profile['original'],
            expected_plan_now=original_profile['plan_now'],
            expected_policy=original_profile['policy'],
            accepted_profile_states=original_profile['profile_states'],
            eligible_records=records,
        )

    records = source['rich_source']['records']
    validate_candidate(original, bound(records))
    if any(c['state'] not in ('not_checked', 'unknown') or c['evidence_refs'] for c in original['date_checks']):
        raise Denied('original dated evidence requires its qualified reader')
    doc, new_id = manual_change(request, trip, protected)
    content = packed(doc)
    checks = _date_records(content, doc)
    validate_candidate(doc, bound([r for r in records if r['provider'] != 'checks'] + checks))
    calendar = calendar_validation_view(doc)
    dates = tuple(d['date'] for d in calendar['days']) if calendar['calendar']['state'] == 'dated' else ()
    if (
        evaluate(packed(calendar)).status == 'CONFLICT'
        or source_window_conflicts(calendar, needs.fields)
        or (dates and fixed_date_conflicts(calendar, dates, needs.fields.get('fixed_items', ())))
    ):
        raise Conflict('original source or time conflict')
    ctx = TripContext(trip, origin['proposed'], origin['source'])
    projected, _ = needs_projection(calendar, snapshot, {new_id: intent['applies_to']}, ctx)
    expected = dict(intent, item_id=new_id, description=request['replacement']['text'])
    wanted = [expected if row['item_id'] == item else row for row in previous['fixed_items']]
    if packed(dict(previous, fixed_items=wanted)) != projected.content:
        raise Conflict('other NEEDS changes')
    return _review(
        repo, cur, request, trip, origin, snapshot, profile, content, checks, projected.content, expires_at
    )


def _date_records(content, doc):
    # Only the engine's invalidation is new evidence. Never assert weather or
    # opening hours from a prior check after a place has changed.
    return [
        dict(
            provider='checks',
            kind=c['kind'],
            reference='stop-reset:' + _hash(content) + ':' + c['kind'],
            sha256=_hash(packed(c)),
            payload=c,
        )
        for c in doc['date_checks']
    ]


def _review(repo, cur, request, trip, origin, snapshot, profile, content, checks, proposed, expires_at):
    item = request['item_id']
    origins = _origins_at(repo, cur, trip.trip_id, trip.version)
    marks = ['user'] if origins.get(item, 'user') == 'user' else []
    evidence = _hash(
        packed([_hash(origin['source']), _hash(origin['proposed']), _hash(snapshot.raw), profile, checks])
    )
    return pending_review(repo.scope, request, content, marks, evidence, proposed, expires_at)


def preview_guard(repo, boundary, principal):
    """Pin the original database and Memory authorities through serialization.

    The live checks still run under lease. After release only the bound
    dependencies and policy can be checked, never the expired lease itself.
    """
    from cj_memory.api_scope_hold import ApiMemoryScopeHolder
    from .rich_undo_sources import ApiRichUndoSources

    extra = repo.rich_undo_sources
    if not isinstance(extra, ApiRichUndoSources):
        return None
    database, holder = extra.database, extra.memory_holder
    if not isinstance(holder, ApiMemoryScopeHolder):
        return None
    configuration = holder.configuration
    if database is None or configuration is None or repo.needs_edits is None:
        return None
    edits = repo.needs_edits
    source = edits.source
    profile = configuration.collection.profiles.get(principal.subject)

    def check():
        if (
            repo.needs_edits is not edits
            or edits.source is not source
            or repo.rich_undo_sources is not extra
            or extra.database is not database
            or boundary.database is not database
            or source.database is not database
            or extra.memory_holder is not holder
            or holder.database is not database
            or holder.configuration is not configuration
            or profile is None
            or configuration.collection.profiles.get(principal.subject) is not profile
            or profile.expires_at <= datetime.now(timezone.utc)
        ):
            raise Denied('preview source binding changed')

    return check


@contextmanager
def _held(repo, request):
    """Original RUN → MESSAGE → Memory → NEEDS. Acquire Trip only inside these leases."""
    from cj_api.local_app import scope_for
    from cj_api.lio_exploration_profile import CONTEXT, decode_context
    from cj_api.local_lio_rich_source import policy_descriptor

    if (
        not repo.rich
        or repo.needs_edits is None
        or repo.rich_undo_sources is None
        or type(repo.confirm) is not ConfirmationSigner
    ):
        raise Denied('protected rich sources unavailable')
    source = repo.needs_edits.source
    extra = repo.rich_undo_sources
    principal = source.admit()
    check_binding = preview_guard(repo, source, principal)
    if check_binding is None:
        raise Denied('protected preview binding unavailable')
    check_binding()
    database, holder = extra.database, extra.memory_holder
    owner = scope_for(principal.issuer, principal.subject)
    cid = request['conversation_id']
    with repo.transaction() as cur:
        trip = _revision(repo, cur, request['trip_id'], request['expected_version'])
        origin = current_origin(cur, repo, trip)
        if (origin['message_scope'], origin['needs_scope'], origin['needs_id']) != (
            owner,
            needs_scope_for(owner),
            lio_needs_id(owner, cid),
        ):
            raise Denied('wrong original binding')
        root = json.loads(origin['source'])
        if root['version'] != PLAN_SOURCE:
            raise Denied('original native plan required')
        ref = root['calendar_basis']['fixed_bindings']['reference']
        if ref['conversation_id'] != cid or ref['run_id'] != origin['run_id']:
            raise Denied('original conversation changed')
    snapshot = source.capture(origin['needs_id'], origin['needs_version'])
    with (
        database.run_repository(owner).transaction(),
        history_sources(source, origin) as message,
        holder.hold(message) as memory,
        source.hold(snapshot) as check_needs,
    ):
        check_binding()
        profile = extra._profile(message, origin)
        profile_raw = profile[-1].removeprefix(CONTEXT)
        saved = decode_context(profile_raw)
        if (
            saved.memory_epoch != memory.epoch
            or root['planning_profile']['profile']['memory_epoch'] != memory.epoch
            or profile[1] != origin['run_id']
            or packed(root['planning_profile']['profile']) != packed(json.loads(profile_raw))
            or root['planning_profile']['policy'] != policy_descriptor()
        ):
            raise Denied('current profile or Memory epoch changed')

        def check(cur):
            message.check()
            memory.check()
            check_needs()
            check_binding()
            if extra._profile(message, origin) != profile:
                raise Denied('current profile changed')
            check_binding()

        yield trip, origin, snapshot, profile, check
    check_binding()


@contextmanager
def _selected(repo, request, *, preparing=False):
    committed = False
    try:
        with _held(repo, request) as (trip, origin, snapshot, profile, check):
            with repo.transaction(before_commit=check) as cur:
                refuse_withdrawn(repo, cur, trip.trip_id)
                cur.execute(
                    'SELECT 1 FROM cj_journey WHERE scope=%s AND trip_id=%s', (repo.scope, trip.trip_id)
                )
                if cur.fetchone():
                    raise Denied('Journey copies are excluded')
                NeedsEdits._selected(cur, repo, trip, origin)
                if (
                    NeedsEdits._trip(cur, repo, trip.trip_id) != trip
                    or current_origin(cur, repo, trip) != origin
                ):
                    raise Conflict('selected Trip or source changed')
                yield cur, trip, origin, snapshot, profile
            committed = preparing
    except BaseException as error:
        # The Trip transaction can finish before an enclosing lease fails on exit.
        if committed:
            raise CommitUnknown('query the original stop preparation') from error
        raise


def selected_review(repo, raw, expires_at):
    """Original non-persistent preview. Never accept it as a preparation or lease."""
    request = preparation(raw)
    with _selected(repo, request) as (cur, trip, origin, snapshot, profile):
        cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())')
        if type(expires_at) is not int or cur.fetchone()[0] >= expires_at:
            raise Conflict('expired preparation')
        return _candidate(repo, cur, request, trip, origin, snapshot, profile, expires_at)


def _original(repo, request_id):
    with repo.transaction() as cur:
        cur.execute(
            'SELECT original_input FROM cj_trip_needs_edit WHERE scope=%s AND request_id=%s',
            (repo.scope, request_id),
        )
        row = cur.fetchone()
        return None if row is None else bytes(row[0])


def stop_preparation(repo, request_id):
    raw = _original(repo, identifier(request_id))
    if raw is None:
        return None
    request = preparation(raw)
    if request['request_id'] != request_id:
        raise Denied('original stop request ID changed')
    with _selected(repo, request) as held:
        return _stored(repo, request, raw, *held)


def prepare_stop(repo, request):
    previous = _original(repo, request.request_id)
    if previous is not None and previous != request.raw:
        raise Conflict('stop preparation ID input conflict')
    value = request.manual_request()
    with _selected(repo, value, preparing=True) as held:
        cur, trip, origin, snapshot, profile = held
        # A concurrent writer may have finished while the source locks were acquired.
        prior = _stored(repo, value, request.raw, *held, required=previous is not None)
        if prior is not None:
            return prior
        cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())')
        expires = int(cur.fetchone()[0]) + 300
        pending = _candidate(repo, cur, value, trip, origin, snapshot, profile, expires)
        _publish(repo, cur, request, trip, origin, snapshot, pending)
        return pending.review


def _publish(repo, cur, request, trip, origin, snapshot, pending):
    """One scope lock and transaction for the proposal, source and original display."""
    p = pending.detail.proposal
    if len(snapshot.raw) > 4_000_000 or len(pending.proposed) > 131072:
        raise Denied('stop preparation exceeds the source storage bound')
    repo._insert_pending(cur, p, pending.detail.candidate_hash)
    cur.execute(
        'INSERT INTO cj_trip_needs_basis(scope,proposal_id,message_scope,run_id,needs_scope,needs_id,'
        'needs_version,source_input,source_sha256,proposed_input) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        (
            repo.scope,
            p.proposal_id,
            origin['message_scope'],
            origin['run_id'],
            origin['needs_scope'],
            origin['needs_id'],
            origin['needs_version'],
            snapshot.raw,
            _hash(snapshot.raw),
            pending.proposed,
        ),
    )
    cur.execute(
        'INSERT INTO cj_trip_needs_edit(scope,request_id,proposal_id,trip_id,original_input,original_content,diff) '
        'VALUES(%s,%s,%s,%s,%s,%s,%s)',
        (
            repo.scope,
            request.request_id,
            p.proposal_id,
            trip.trip_id,
            request.raw,
            trip.content,
            pending.review,
        ),
    )


def _stored(repo, request, raw, cur, trip, origin, snapshot, profile, *, required=True):
    """Verify the stored bytes against their original authority. Never rerun the edit engine."""
    cur.execute(
        'SELECT e.original_input,e.original_content,e.diff,e.trip_id,e.proposal_id,b.message_scope,b.run_id,'
        'b.needs_scope,b.needs_id,b.needs_version,b.source_input,b.source_sha256,b.proposed_input '
        'FROM cj_trip_needs_edit e LEFT JOIN cj_trip_needs_basis b USING(scope,proposal_id) '
        'WHERE e.scope=%s AND e.request_id=%s',
        (repo.scope, request['request_id']),
    )
    row = cur.fetchone()
    if row is None:
        if required:
            raise Denied('original stop preparation disappeared')
        return None
    saved_input, saved_trip, review, trip_id, proposal_id = row[:5]
    source, source_hash, proposed = row[10:]
    if bytes(saved_input) != raw:
        raise Conflict('stop preparation ID input conflict')
    if (
        bytes(saved_trip) != trip.content
        or trip_id != trip.trip_id
        or request['original_hash'] != _hash(trip.content)
        or row[5:10]
        != (
            origin['message_scope'],
            origin['run_id'],
            origin['needs_scope'],
            origin['needs_id'],
            origin['needs_version'],
        )
        or bytes(source) != snapshot.raw
        or source_hash != _hash(snapshot.raw)
    ):
        raise Denied('stop preparation source changed')
    p, digest, status = repo._proposal(cur, proposal_id)
    if p.basis_version != BASIS or status not in ('pending', 'expired', 'superseded'):
        raise Denied('original stop preparation unavailable or requires decision evidence')
    doc = json.loads(p.content)
    if doc.get('content_version') != 'structured.4':
        raise Denied('original structured.4 candidate required')
    checks = _date_records(p.content, doc)
    original = _review(
        repo, cur, request, trip, origin, snapshot, profile, p.content, checks, bytes(proposed), p.expires_at
    )
    stored = bytes(review)
    if original.detail.proposal != p or original.detail.candidate_hash != digest or original.review != stored:
        raise Denied('stored stop review differs from its protected original')
    if status == 'pending':
        return stored
    return packed(dict(json.loads(stored), status=status))


@dataclass(frozen=True, repr=False)
class OriginalDecision:
    """Private evidence from a single guarded lookup. Never a public receipt."""

    preparation: bytes
    original: Trip
    pending: Pending
    decision: bytes
    issued: bytes
    receipt_input: bytes
    receipt: Receipt
    status: str
    committed_at: Decimal | None


def verify_terminal(scope, signer, conversation_id, original, incoming):
    """Check one retained association, not current eligibility or permission to write.

    The caller must establish uniqueness, hold the original sources and supply the
    original database time of the accepted action. No re-issue on any branch.
    """
    if type(signer) is not ConfirmationSigner or original is None or original.decision is None:
        raise Denied('original association unavailable')
    if original.decision != incoming:
        raise Conflict('different original decision')
    req = preparation(original.preparation)
    if req['conversation_id'] != conversation_id:
        raise Denied('different original conversation')
    before = original.original
    if (before.trip_id, before.version, _hash(before.content)) != (
        req['trip_id'],
        req['expected_version'],
        req['original_hash'],
    ):
        raise Conflict('original revision changed')
    pending = original.pending
    proposal = pending.detail.proposal
    review = json.loads(pending.review)
    if (
        pending_review(
            scope,
            req,
            proposal.content,
            review['marks'],
            pending.evidence_hash,
            pending.proposed,
            proposal.expires_at,
        )
        != pending
    ):
        raise Conflict('inconsistent original stop review')
    choice = check_choice(pending, original.decision)
    receipt = original.receipt
    if receipt is None or original.issued is None or original.issued != original.receipt_input:
        raise Denied('missing or mismatched signed receipt')
    values = json.loads(original.issued)
    if type(values) is not list or len(values) != 5:
        raise Denied('original action unavailable')
    action = Action(*values)
    if action.raw() != original.issued or action != Action(**choice, confirmation_ref=action.confirmation_ref):
        raise Conflict('signed action differs from the original decision')
    accepted = action.kind == 'accept'
    expected = proposal.expected_version + 1 if accepted else None
    if receipt != Receipt(
        **choice, trip_id=proposal.trip_id, committed_version=expected
    ) or original.status != ('accepted' if accepted else 'rejected'):
        raise Conflict('receipt association changed')
    if accepted:
        if (
            not isinstance(original.committed_at, Decimal)
            or not original.committed_at.is_finite()
            or original.committed_at <= 0
        ):
            raise Denied('original acceptance time missing')
        signer.check_recorded_acceptance(scope, action, proposal, original.committed_at)
    else:
        if original.committed_at is not None:
            raise Denied('a rejection cannot have a Trip commit')
        signer.check_recorded_rejection(scope, action, proposal)
    return packed(dict(review, status=original.status))


def check_restore_target(scope, signer, conversation_id, original, head, current, target, undo_id):
    """Necessary checks only. The undo writer must still hold both revision sources."""
    if original is None:
        raise Denied('original decision required')
    verify_terminal(scope, signer, conversation_id, original, original.decision)
    before = original.original
    if (
        original.status != 'accepted'
        or identifier(undo_id) == original.receipt.action_id
        or TripHead.from_trip(current) != head
        or current != Trip(before.trip_id, before.version + 1, original.pending.detail.proposal.content)
    ):
        raise Conflict('not the current confirmed replacement')
    expected = dict(
        trip_id=before.trip_id,
        expected_version=current.version,
        original_hash=_hash(current.content),
        content_version='structured.4',
        restore_version=before.version,
        restore_hash=_hash(before.content),
        restore_content_version='structured.4',
    )
    if packed(target) != packed(expected):
        raise Conflict('undo target changed')
    protect_fixed(current, before)
