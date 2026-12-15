"""Single-stop computation for an original, selected rich Trip (#1723, #2136 B).

No endpoint, writer, signer or persistence. The caller owns the authenticated source
leases. An old plan's observations cannot authorize a new matched selection.
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json

from cj_strict_json import reject_duplicates

from .domain import Conflict, Denied, Proposal, ProposalDetail, identifier, packed
from .rich_source import digest
from .structured import _text
from .structured_v4 import parse
from .trip_ops import apply_ops

BASIS = 'trip-stop-replace.1'


def _object(raw, size, version, fields):
    if type(raw) is not bytes or not 0 < len(raw) <= size:
        raise ValueError('bounded stop request required')
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(ValueError, 'duplicate key'))
        if type(data) is not dict or set(data) != fields or data['version'] != version or packed(data) != raw:
            raise ValueError('canonical stop request required')
    except RecursionError:
        raise ValueError('stop request too deep') from None
    return data


def _envelope(raw):
    from cj_message.demo_dialogue import LIO_CHAT_PATTERN

    value = _object(
        raw,
        1_000_000,
        'TRIP-stop-replace.1',
        {
            'version',
            'request_id',
            'conversation_id',
            'trip_id',
            'expected_version',
            'original_hash',
            'item_id',
            'replacement',
        },
    )
    for key in ('request_id', 'trip_id', 'item_id', 'conversation_id'):
        identifier(value[key])
    digest(value['original_hash'])
    version = value['expected_version']
    if (
        not LIO_CHAT_PATTERN.fullmatch(value['conversation_id'])
        or type(version) is not int
        or not 1 <= version <= 2**63 - 2
    ):
        raise ValueError('original conversation and version required')
    return value


def _manual(value):
    change = value['replacement']
    if type(change) is not dict:
        raise ValueError('explicit replacement required')
    if change.get('state') == 'matched':
        raise Denied('a new authorized provider selection is required')
    if set(change) != {'state', 'text'} or change['state'] != 'unconfirmed':
        raise ValueError('explicit manual replacement required')
    _text(change['text'], 500)
    return value


def preparation(raw):
    return _manual(_envelope(raw))


@dataclass(frozen=True, repr=False)
class StopPreparation:
    """Capture the business ID from the same immutable bytes used for recovery."""

    raw: bytes
    request_id: str = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, 'request_id', _envelope(self.raw)['request_id'])

    def manual_request(self):
        # Reject same-ID changes before assessing the new selection's eligibility.
        return _manual(json.loads(self.raw))


def decision(raw):
    value = _object(raw, 32768, 'TRIP-stop-decision.1', {'version', 'decision', 'review_sha256'})
    digest(value['review_sha256'])
    choice = value['decision']
    if (
        type(choice) is not dict
        or set(choice) != {'action_id', 'proposal_id', 'kind', 'candidate_hash'}
        or choice['kind'] not in ('accept', 'reject')
    ):
        raise ValueError('exact stop decision required')
    identifier(choice['action_id'])
    identifier(choice['proposal_id'])
    digest(choice['candidate_hash'])
    return value


def manual_change(request, trip, protected):
    """Return a private working copy. This is not an approved candidate."""
    if (request['trip_id'], request['expected_version'], request['original_hash']) != (
        trip.trip_id,
        trip.version,
        sha256(trip.content).hexdigest(),
    ):
        raise Conflict('original Trip changed')
    original = parse(trip.content)
    item_id = request['item_id']
    slot = next((i for i, item in enumerate(original['items']) if item['id'] == item_id), None)
    if slot is None:
        raise Conflict('original stop missing')
    old = original['items'][slot]
    if (
        old['kind'] not in ('sight', 'meal', 'free_time')
        or old['fixed'] != {'state': 'known', 'value': False}
        or old['verification'] != 'pending'
        or old['evidence']
        or old['source_refs']
        or old['source_category'] != 'unknown'
    ):
        raise Denied('only explicitly unlocked suggestions may change')
    choice = request['replacement']
    if choice['state'] != 'unconfirmed':
        raise Denied('manual name required')
    op = dict(op='replace_item', item=item_id, text=choice['text'])
    doc = apply_ops(original, [op], protected_ids=protected, seed=request['request_id']).document
    new = doc['items'][slot]
    if new['schedule'] != old['schedule']:
        raise Conflict('replacement changed the original slot')
    return doc, new['id']


@dataclass(frozen=True, repr=False)
class Pending:
    detail: ProposalDetail
    review: bytes
    proposed: bytes
    evidence_hash: str


def pending_review(scope, request, content, marks, evidence_hash, proposed, expires_at):
    """Bind every preview input to the proposal ID, including facts outside the Trip content."""
    digest(evidence_hash)
    if marks not in ([], ['user']) or type(expires_at) is not int or not 0 < expires_at < 2**63:
        raise ValueError('invalid manual review metadata')
    key = sha256(
        packed(
            [
                scope,
                request,
                marks,
                evidence_hash,
                sha256(proposed).hexdigest(),
                sha256(content).hexdigest(),
                expires_at,
            ]
        )
    ).hexdigest()
    proposal = Proposal(
        'stop-' + key, request['trip_id'], request['expected_version'], BASIS, expires_at, content
    )
    candidate_hash = proposal.digest(scope)
    review = packed(
        dict(
            version='TRIP-stop-review.1',
            request=request,
            proposal_id=proposal.proposal_id,
            candidate_hash=candidate_hash,
            expires_at=expires_at,
            status='pending',
            marks=marks,
            content=json.loads(content),
            content_sha256=sha256(content).hexdigest(),
        )
    )
    # The cap is on the entire canonical response including the fresh trace UUID.
    if len(review) + len(b'{"request_id":"","review":}') + 36 > 2_000_000:
        raise Denied('preparation response too large')
    return Pending(ProposalDetail(proposal, candidate_hash, 'pending'), review, proposed, evidence_hash)


def check_choice(pending, raw):
    envelope = decision(raw)
    choice = envelope['decision']
    if (
        envelope['review_sha256'] != sha256(pending.review).hexdigest()
        or choice['proposal_id'] != pending.detail.proposal.proposal_id
        or choice['candidate_hash'] != pending.detail.candidate_hash
    ):
        raise Conflict('not the displayed proposal')
    return choice


def check_new_decision(stored, rebuilt, raw, *, now):
    """Only after the original-action lookup. Does not grant authority to sign."""
    if stored != rebuilt or not 0 < now < stored.detail.proposal.expires_at:
        raise Conflict('stale review')
    return check_choice(stored, raw)
