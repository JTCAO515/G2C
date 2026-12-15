"""Single-stop core on synthetic structured.4 bytes. No route or write permission."""

from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import secrets
from unittest.mock import patch

import pytest

from cj_trip.confirmation import ConfirmationSigner
from cj_trip.lio_history import TripHead
from cj_trip.domain import Action, Conflict, Denied, Receipt, Trip, packed
from cj_trip.stop_replacement import preparation, manual_change, pending_review, check_new_decision
from cj_trip.stop_store import OriginalDecision, verify_terminal, check_restore_target
from cj_trip.trip_ops import OpRejected

CONTRACT = Path(__file__).resolve().parents[3] / 'contracts/trip'
EXAMPLE = json.loads((CONTRACT / 'stop-replacement-examples.1.json').read_bytes())
ORIGINAL = json.loads((CONTRACT / 'structured-examples.4.json').read_bytes())['cases']['matched']['content']
REQUEST = dict(EXAMPLE['prepare'], replacement=dict(state='unconfirmed', text='演示地点2'))
CID = REQUEST['conversation_id']
OWNER = 'synthetic-owner'
TRIP = Trip(REQUEST['trip_id'], 3, packed(ORIGINAL))
NOW = 1800000000


def candidate():
    request = preparation(packed(REQUEST))
    doc, _ = manual_change(request, TRIP, frozenset())
    return pending_review(OWNER, request, packed(doc), ['user'], '2' * 64, b'{}', NOW + 300)


def record(kind='accept'):
    pending = candidate()
    proposal = pending.detail.proposal
    choice = dict(
        action_id='choice-1',
        kind=kind,
        proposal_id=proposal.proposal_id,
        candidate_hash=pending.detail.candidate_hash,
    )
    raw = packed(
        dict(version='TRIP-stop-decision.1', review_sha256=sha256(pending.review).hexdigest(), decision=choice)
    )
    checked = check_new_decision(pending, candidate(), raw, now=NOW)
    signer = ConfirmationSigner(secrets.token_bytes(32), clock=lambda: NOW)
    action = signer.issue(
        OWNER,
        pending.detail,
        kind=checked['kind'],
        action_id=checked['action_id'],
        candidate_hash=checked['candidate_hash'],
    ).action
    accepted = kind == 'accept'
    receipt = Receipt(**choice, trip_id=TRIP.trip_id, committed_version=4 if accepted else None)
    archive = OriginalDecision(
        packed(REQUEST),
        TRIP,
        pending,
        raw,
        action.raw(),
        action.raw(),
        receipt,
        'accepted' if accepted else 'rejected',
        Decimal(NOW + 1) if accepted else None,
    )
    return signer, archive


def test_manual_replacement_keeps_slot_and_invalidates_both_legs():
    value = json.loads(candidate().review)
    assert value['request'] == REQUEST and value['status'] == 'pending' and value['marks'] == ['user']
    after = value['content']
    old, new = ORIGINAL['items'][1], after['items'][1]
    assert old['place']['name_zh'] == new['place']['name_zh'] and old['id'] != new['id']
    assert old['schedule'] == new['schedule'] and old['kind'] == new['kind']
    assert after['items'][:1] + after['items'][2:] == ORIGINAL['items'][:1] + ORIGINAL['items'][2:]
    assert new['place']['state'] == 'unconfirmed'
    assert all(
        new['place'][key] is None
        for key in ('amap_id', 'source', 'address', 'coordinate', 'coordinate_role', 'name_en_source')
    )
    assert not new['reason_refs'] and new['tip'] is new['note'] is None
    assert all(
        leg['state'] == 'unconfirmed'
        and all(leg[k] is None for k in ('mode', 'source', 'duration_seconds', 'distance_m'))
        for leg in after['legs'][:2]
    )
    assert after['legs'][2:] == ORIGINAL['legs'][2:]


def test_no_authority_from_old_selection_or_noncanonical_input():
    with pytest.raises(Denied):
        preparation(packed(EXAMPLE['prepare']))
    for raw in (
        packed(REQUEST) + b' ',
        packed(dict(REQUEST, expected_version=3.0)),
        packed(dict(REQUEST, extra=1)),
        b'{"request_id":"other",' + packed(REQUEST)[1:],
    ):
        with pytest.raises(ValueError):
            preparation(raw)
    with pytest.raises(OpRejected):
        manual_change(REQUEST, TRIP, {'item-2'})
    with pytest.raises(Conflict):
        manual_change(REQUEST, replace(TRIP, version=4), ())


@pytest.mark.parametrize(
    'lock', [{'state': 'unknown'}, {'state': 'missing'}, {'state': 'known', 'value': True}]
)
def test_ambiguous_or_locked_never_proposed(lock):
    doc = json.loads(TRIP.content)
    doc['items'][1]['fixed'] = lock
    raw = packed(doc)
    with pytest.raises(Denied):
        manual_change(dict(REQUEST, original_hash=sha256(raw).hexdigest()), replace(TRIP, content=raw), ())


def test_engine_time_clearing_is_a_conflict():
    doc = json.loads(TRIP.content)
    doc['items'][1]['schedule']['start']['time']['value'] = '10:30'
    raw = packed(doc)
    with pytest.raises(Conflict, match='slot'):
        manual_change(dict(REQUEST, original_hash=sha256(raw).hexdigest()), replace(TRIP, content=raw), ())


@pytest.mark.parametrize('kind', ['accept', 'reject'])
def test_original_receipt_and_signature_are_jointly_required(kind):
    signer, recorded = record(kind)

    def verify(row):
        return verify_terminal(OWNER, signer, CID, row, recorded.decision)

    other = ConfirmationSigner(secrets.token_bytes(32), clock=lambda: NOW)
    choice = json.loads(recorded.decision)['decision']
    wrong = other.issue(
        OWNER,
        recorded.pending.detail,
        action_id=choice['action_id'],
        kind=kind,
        candidate_hash=choice['candidate_hash'],
    ).action.raw()
    malformed = Action(**choice, confirmation_ref='tc1.invalid').raw()
    with (
        patch.object(ConfirmationSigner, '_now', side_effect=AssertionError('no current clock')),
        patch.object(ConfirmationSigner, 'issue', side_effect=AssertionError('no reissue')),
    ):
        assert verify(recorded) == packed(dict(json.loads(recorded.pending.review), status=recorded.status))
        for invalid in (wrong, malformed):
            with pytest.raises(Denied):
                verify(replace(recorded, issued=invalid, receipt_input=invalid))
    with pytest.raises(Denied):
        verify(replace(recorded, receipt_input=wrong))
    with pytest.raises(Denied):
        verify(replace(recorded, receipt=None))
    with pytest.raises(Conflict):
        verify(replace(recorded, receipt=replace(recorded.receipt, action_id='another')))
    with pytest.raises(Conflict):
        verify(replace(recorded, decision=recorded.decision + b' '))
    with pytest.raises(Conflict):
        verify_terminal('another-owner', signer, CID, recorded, recorded.decision)
    with pytest.raises(Denied):
        verify_terminal(OWNER, signer, 'lio-dialogue-' + 'b' * 32, recorded, recorded.decision)
    with pytest.raises(Denied):
        verify(replace(recorded, committed_at=None if kind == 'accept' else Decimal(NOW)))
    if kind == 'accept':
        with pytest.raises(Denied):
            verify(replace(recorded, committed_at=Decimal(NOW + 300)))


def test_mark_and_evidence_drift_even_with_changed_local_digest():
    signer, row = record()
    review = packed(dict(json.loads(row.pending.review), marks=[]))
    changed = replace(row.pending, review=review)
    decision = packed(dict(json.loads(row.decision), review_sha256=sha256(review).hexdigest()))
    with pytest.raises(Conflict):
        verify_terminal(OWNER, signer, CID, replace(row, pending=changed, decision=decision), decision)
    with pytest.raises(Conflict):
        check_new_decision(row.pending, replace(row.pending, evidence_hash='3' * 64), row.decision, now=NOW)
    with pytest.raises(Conflict):
        check_new_decision(row.pending, row.pending, row.decision, now=NOW + 300)


def test_restore_requires_the_original_acceptance_and_both_adjacent_snapshots():
    signer, row = record()
    current = Trip(TRIP.trip_id, 4, row.pending.detail.proposal.content)
    selected = TripHead.from_trip(current)
    target = dict(EXAMPLE['undo']['target'], original_hash=sha256(current.content).hexdigest())
    check_restore_target(OWNER, signer, CID, row, selected, current, target, 'undo-1')
    for head, original, aid in (
        (replace(current, version=5), target, 'undo-1'),
        (current, dict(target, restore_hash='0' * 64), 'undo-1'),
        (current, target, row.receipt.action_id),
    ):
        with pytest.raises(Conflict):
            check_restore_target(OWNER, signer, CID, row, selected, head, original, aid)
    with pytest.raises(Conflict):
        check_restore_target(
            OWNER, signer, CID, row, replace(selected, content_sha256='0' * 64), current, target, 'undo-1'
        )
    other, refused = record('reject')
    with pytest.raises(Conflict):
        check_restore_target(OWNER, other, CID, refused, selected, current, target, 'undo-1')


@pytest.mark.parametrize('version', [0, 1, 2**63 - 2, 2**63 - 1, 2**63])
def test_expected_version_matches_history_v4(version):
    history = json.loads((CONTRACT.parent / 'message/lio-trip-history-schema.4.json').read_bytes())
    limits = history['$defs']['Version']
    raw = packed(dict(REQUEST, expected_version=version))
    if limits['minimum'] <= version <= limits['maximum']:
        assert preparation(raw)['expected_version'] == version
    else:
        with pytest.raises(ValueError):
            preparation(raw)


@pytest.mark.parametrize(
    'when',
    [
        Decimal(1),
        Decimal(NOW - 300) - Decimal('0.000001'),
        Decimal(NOW + 300),
        Decimal('NaN'),
        Decimal('Infinity'),
        None,
    ],
)
def test_impossible_commit_time_blocks_recovery_and_restore(when):
    signer, row = record()
    row = replace(row, committed_at=when)
    current = Trip(TRIP.trip_id, 4, row.pending.detail.proposal.content)
    target = dict(EXAMPLE['undo']['target'], original_hash=sha256(current.content).hexdigest())
    with pytest.raises(Denied):
        verify_terminal(OWNER, signer, CID, row, row.decision)
    with pytest.raises(Denied):
        check_restore_target(OWNER, signer, CID, row, TripHead.from_trip(current), current, target, 'undo-1')


def test_historical_window_uses_signed_expiry_and_original_maximum_not_today():
    # Different permitted issuance times can produce the very same signed expiry.
    signer, row = record()
    signed = json.loads(row.issued)
    issuer = ConfirmationSigner(signer.key, lifetime_seconds=600, clock=lambda: NOW - 300)
    proof = issuer.issue(
        OWNER, row.pending.detail, action_id=signed[0], kind=signed[1], candidate_hash=signed[3]
    ).action
    assert proof.raw() == row.issued
    later = ConfirmationSigner(signer.key, lifetime_seconds=1, clock=lambda: NOW + 1000)
    for stamp in (Decimal(NOW - 300), Decimal(NOW + 300) - Decimal('0.000001')):
        original = replace(row, committed_at=stamp)
        assert json.loads(verify_terminal(OWNER, later, CID, original, row.decision))['status'] == 'accepted'


def test_original_signature_can_expire_before_the_review():
    signer, row = record()
    issue = ConfirmationSigner(signer.key, lifetime_seconds=30, clock=lambda: NOW)
    choice = json.loads(row.decision)['decision']
    signed = issue.issue(
        OWNER,
        row.pending.detail,
        action_id=choice['action_id'],
        kind='accept',
        candidate_hash=choice['candidate_hash'],
    )
    assert signed.expires_at == NOW + 30 < row.pending.detail.proposal.expires_at
    action = signed.action.raw()
    original = replace(row, issued=action, receipt_input=action)
    assert json.loads(verify_terminal(OWNER, signer, CID, original, row.decision))['status'] == 'accepted'
    current = Trip(TRIP.trip_id, 4, row.pending.detail.proposal.content)
    target = dict(EXAMPLE['undo']['target'], original_hash=sha256(current.content).hexdigest())
    for verifier, record_row in (
        (None, original),
        (ConfirmationSigner(secrets.token_bytes(32)), original),
        (signer, replace(original, committed_at=Decimal(signed.expires_at))),
        (signer, replace(original, committed_at=Decimal(signed.expires_at + 1))),
    ):
        with pytest.raises(Denied):
            verify_terminal(OWNER, verifier, CID, record_row, row.decision)
        with pytest.raises(Denied):
            check_restore_target(OWNER, verifier, CID, record_row, TripHead.from_trip(current), current, target, 'undo-1')


@pytest.mark.parametrize('target', ['database', 'memory_holder', 'holder_database', 'configuration'])
@pytest.mark.parametrize('remove', [False, True])
def test_stop_binding_stays_pinned_through_serialization(target, remove):
    """Exercise the real response fence in the CI Trip suite, with no PG lease double."""
    from contextlib import ExitStack
    from copy import copy
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from cj_auth.admission import AdmissionChecker
    from cj_auth.interfaces import CJAccessFacts, Fact, TrustedPrincipal, VerificationResult, VerificationStatus
    from cj_api.lio_trip_routes import LioTripBoundary
    from cj_memory.api_scope_hold import ApiMemoryScopeHolder
    from cj_trip.postgres import Repository
    from cj_trip.rich_undo_sources import ApiRichUndoSources

    user = TrustedPrincipal('issuer', 'traveler', 'audience', 1, 1, 9999999999)

    checker = AdmissionChecker(
        SimpleNamespace(verify=lambda token: VerificationResult(VerificationStatus.VALID, user)),
        SimpleNamespace(evaluate=lambda principal: CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.YES)),
    )

    database = SimpleNamespace()
    profile = SimpleNamespace(expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
    config = SimpleNamespace(collection=SimpleNamespace(profiles={user.subject: profile}))
    holder = ApiMemoryScopeHolder(database, config)
    extra = ApiRichUndoSources(database, holder)
    boundary = LioTripBoundary(database, checker, None, calendar=True, rich_undo_sources=extra)
    obj, name, bound = {
        'database': (extra, 'database', database),
        'memory_holder': (extra, 'memory_holder', holder),
        'holder_database': (holder, 'database', database),
        'configuration': (holder, 'configuration', config),
    }[target]

    def project(context):
        return context.preview_stop(b'input', NOW)

    with patch.object(Repository, 'preview_stop', return_value=b'private'):
        assert boundary.with_operation('synthetic', project) == b'private'
        with ExitStack() as stack:

            def swap(context):
                data = project(context)
                assert data == b'private'
                stack.enter_context(patch.object(obj, name, None if remove else copy(bound)))
                return data

            with pytest.raises(Denied, match='preview source binding changed'):
                boundary.with_operation('synthetic', swap)
        assert boundary.with_operation('synthetic', project) == b'private'


def test_prepare_uses_original_business_id_before_selection_and_never_promotes_matched():
    from cj_trip.stop_replacement import StopPreparation
    from cj_trip.stop_store import prepare_stop

    original = packed(REQUEST)
    matched = StopPreparation(packed(EXAMPLE['prepare']))
    assert matched.request_id == REQUEST['request_id']
    with patch('cj_trip.stop_store._original', return_value=original), pytest.raises(Conflict):
        prepare_stop(None, matched)
    with patch('cj_trip.stop_store._original', return_value=None), pytest.raises(Denied):
        prepare_stop(None, matched)
    with pytest.raises(ValueError):
        StopPreparation(original + b' ')


def test_stop_lookup_rechecks_the_stored_display_and_authority_without_renewing():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from cj_trip import stop_store

    raw = packed(REQUEST)
    origin = dict(
        message_scope='owner',
        run_id='run',
        needs_scope='needs',
        needs_id='id',
        needs_version=3,
        source=b'original-source',
        proposed=b'original-needs',
    )
    snapshot = SimpleNamespace(raw=b'snapshot')
    profile = ('current',)
    cur = Mock()
    repo = Mock(scope=OWNER)
    cur.fetchall.return_value = []
    content = candidate().detail.proposal.content
    checks = stop_store._date_records(content, json.loads(content))
    # The stored pending display may outlive its confirmation window.
    pending = stop_store._review(
        repo, cur, REQUEST, TRIP, origin, snapshot, profile, content, checks, b'{}', 1
    )
    p = pending.detail.proposal
    row = (
        raw,
        TRIP.content,
        pending.review,
        TRIP.trip_id,
        p.proposal_id,
        'owner',
        'run',
        'needs',
        'id',
        3,
        snapshot.raw,
        sha256(snapshot.raw).hexdigest(),
        pending.proposed,
    )

    def read(values=row, status='pending', current=profile):
        cur.fetchone.return_value = values
        repo._proposal.return_value = p, pending.detail.candidate_hash, status
        return stop_store._stored(repo, REQUEST, raw, cur, TRIP, origin, snapshot, current)

    assert read() == pending.review
    for status in ('expired', 'superseded'):
        assert read(status=status) == packed(dict(json.loads(pending.review), status=status))
    for status in ('accepted', 'rejected'):
        with pytest.raises(Denied):
            read(status=status)
    with pytest.raises(Denied):
        read(current=('changed',))
    with pytest.raises(Denied):
        read(values=None)
    for col, value in (
        (1, b'changed'),
        (2, pending.review + b' '),
        (3, 'other'),
        (6, 'new-run'),
        (9, 4),
        (10, b'new source'),
        (11, '0' * 64),
        (12, b'other projection'),
    ):
        with pytest.raises(Denied):
            read(row[:col] + (value,) + row[col + 1 :])
