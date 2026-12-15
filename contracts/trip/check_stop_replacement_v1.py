"""Offline #1723 / #2136 vectors. No route, persistence, supplier or authority."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator, ValidationError
from referencing.jsonschema import DRAFT202012

from cj_strict_json import reject_duplicates
from cj_trip.confirmation import ConfirmationSigner
from cj_trip.domain import Conflict, Denied, Proposal, ProposalDetail, packed
from cj_trip.journey_places import observed_place_verifier, place_from_record
from cj_trip.manual import ManualEdit
from cj_trip.trip_ops import OpRejected, apply_ops
from contracts.message import check_lio_trip_history_v4 as history
from contracts.message import check_lio_v4
from contracts.trip import check_structured_v4 as rich

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / 'stop-replacement-schema.1.json').read_bytes())
EXAMPLE = json.loads((HERE / 'stop-replacement-examples.1.json').read_bytes())
API = json.loads((HERE.parent / 'api/openapi.json').read_bytes())
API_URI = 'https://go2china.space/contracts/api/openapi.json'
REGISTRY = rich.REGISTRY.with_resource(API_URI, DRAFT202012.create_resource(API))
REGISTRY = REGISTRY.with_resource(history.SCHEMA['$id'], DRAFT202012.create_resource(history.SCHEMA))
WIRE = Draft202012Validator(SCHEMA, registry=REGISTRY)
RECEIPT = Draft202012Validator(API['components']['schemas']['TripActionReceipt'])
OWNER = 'synthetic-owner'
NOW = 1799999900
ORIGINAL = rich.FIXTURES['cases']['matched']['content']
REQUEST = EXAMPLE['prepare']
RECORD = EXAMPLE['synthetic_observation']


def digest(value):
    return sha256(packed(value)).hexdigest()


def decode(raw):
    value = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate field'))
    if packed(value) != raw:
        raise ValueError('original canonical bytes required')
    WIRE.validate(value)
    request = value['request'] if value['version'] == 'TRIP-stop-review.1' else value
    if 'expected_version' in request and type(request['expected_version']) is not int:
        raise ValueError('integer version required')
    return value


def preview(request, *, protected=()):
    """One fixed host snapshot and one independently supplied eligible observation."""
    WIRE.validate(request)
    if (request['conversation_id'], request['trip_id'], request['expected_version'], request['original_hash']) != (
            'lio-dialogue-' + 'a' * 32, 'synthetic-s4-trip', 3, digest(ORIGINAL)):
        raise Conflict('wrong original')
    slot = next((i for i, item in enumerate(ORIGINAL['items']) if item['id'] == request['item_id']), None)
    if slot is None:
        raise OpRejected('unknown_item', 0)
    before = ORIGINAL['items'][slot]
    if before['fixed'] != dict(state='known', value=False):
        raise OpRejected('fixed', 0)
    selection = request['replacement']
    op = dict(op='replace_item', item=request['item_id'])
    case = deepcopy(rich.FIXTURES['cases']['matched'])
    if selection['state'] == 'matched':
        place = place_from_record(RECORD)
        if selection['source'] != place['source'] or selection['amap_id'] != place['amap_id']:
            raise Denied('not the held observation')
        op.update(text=place['name_zh'], place=place)
        case['source']['records'].append(RECORD)
        case['host_expected']['eligible_records'].append(RECORD)
    else:
        op.update(text=selection['text'])
    applied = apply_ops(ORIGINAL, [op], protected_ids=protected, seed=request['request_id'],
                        verify_place=observed_place_verifier([RECORD]))
    content = applied.document
    # The general engine can clear conflicting times. This contract only changes the place.
    if content['items'][slot]['schedule'] != before['schedule']:
        raise Conflict('replacement changed the original schedule')
    rich.validate(content, case['source'], case['host_expected'])
    proposal = Proposal('proposal-9', request['trip_id'], 3, 'trip-stop-replace.1', 1800000000, packed(content))
    review = dict(version='TRIP-stop-review.1', request=request, proposal_id=proposal.proposal_id,
                  candidate_hash=proposal.digest(OWNER), expires_at=proposal.expires_at, status='pending',
                  marks=[], content=content, content_sha256=digest(content))
    WIRE.validate(review)
    return review, proposal


def check_choice(review, envelope, *, owner=OWNER, current=ORIGINAL, version=3, now=NOW):
    """Compare with the stored pending review. No synthetic click grants a real write."""
    WIRE.validate(envelope)
    expected, proposal = preview(REQUEST)
    if owner != OWNER:
        raise Denied('owner')
    if version != REQUEST['expected_version'] or digest(current) != REQUEST['original_hash']:
        raise Conflict('head changed')
    if packed(review) != packed(expected) or envelope['review_sha256'] != digest(expected):
        raise Conflict('review changed')
    choice = envelope['decision']
    if choice['proposal_id'] != proposal.proposal_id:
        raise Conflict('other proposal')
    signer = ConfirmationSigner(b'synthetic-stop-contract-fixture-only', clock=lambda: now)
    detail = ProposalDetail(proposal, expected['candidate_hash'], 'pending')
    prepared = signer.issue(owner, detail, action_id=choice['action_id'], kind=choice['kind'],
                            candidate_hash=choice['candidate_hash'])
    signer.check_before_commit(owner, prepared.action, proposal, now)
    return prepared.action


def outcome(choice, receipt):
    if receipt is None:
        return 'unknown'
    RECEIPT.validate(receipt)
    version = REQUEST['expected_version'] + 1 if choice['kind'] == 'accept' else None
    if receipt != dict(choice, trip_id=REQUEST['trip_id'], committed_version=version):
        raise Conflict('wrong original receipt')
    return 'saved' if version is not None else 'rejected'


def replay(original, incoming, receipt):
    if original != incoming:
        raise Conflict('action ID input conflict')
    return outcome(decode(original)['decision'], receipt)


def can_publish(receipt, detail, head, *, same_binding=True):
    rich.validate_read(detail)
    if not same_binding or outcome(EXAMPLE['accept']['decision'], receipt) != 'saved':
        return False
    trip = detail['trip']
    expected = (receipt['trip_id'], receipt['committed_version'], preview(REQUEST)[0]['content_sha256'])
    return trip is not None and head == expected == (trip['trip_id'], trip['version'], trip['content_sha256'])


def check_undo(undo, receipt, review):
    history.validate(undo)
    accepted = EXAMPLE['accept']
    if outcome(accepted['decision'], receipt) != 'saved' or digest(review) != accepted['review_sha256']:
        raise Conflict('original acceptance required')
    if undo['action_id'] == receipt['action_id']:
        raise Conflict('undo requires a separate action ID')
    target = undo['target']
    if (undo['conversation_id'] != REQUEST['conversation_id'] or target['trip_id'] != receipt['trip_id']
            or target['expected_version'] != receipt['committed_version']
            or target['original_hash'] != review['content_sha256'] or target['restore_hash'] != digest(ORIGINAL)
            or target['content_version'] != 'structured.4' or target['restore_content_version'] != 'structured.4'):
        raise Conflict('wrong undo target')


class StopReplacementChecks(unittest.TestCase):
    def test_schema_and_legacy_consumers(self):
        Draft202012Validator.check_schema(SCHEMA)
        for wire in (REQUEST, EXAMPLE['accept'], preview(REQUEST)[0]):
            self.assertEqual(decode(packed(wire)), wire)
            with self.assertRaises(ValueError):
                ManualEdit.parse(packed(wire))
            with self.assertRaises(ValidationError):
                check_lio_v4.validate(wire)
        with self.assertRaises(ValidationError):
            WIRE.validate(EXAMPLE['undo'])
        with self.assertRaises(ValueError):
            decode(b'{"version":"a","version":"b"}')
        with self.assertRaises(ValueError):
            decode(packed(dict(REQUEST, expected_version=3.0)))

    def test_same_name_new_identity_only_one_slot_and_adjacent_legs(self):
        review, _ = preview(REQUEST)
        self.assertEqual(preview(REQUEST)[0], review)
        after = review['content']
        old, new = ORIGINAL['items'][1], after['items'][1]
        self.assertEqual(old['place']['name_zh'], new['place']['name_zh'])
        self.assertNotEqual(old['id'], new['id'])
        self.assertEqual(new['schedule'], old['schedule'])
        self.assertEqual(new['place']['address'], RECORD['payload']['address'])
        for key in ('items', 'legs'):
            start, end = (1, 2) if key == 'items' else (0, 2)
            self.assertEqual(after[key][:start] + after[key][end:], ORIGINAL[key][:start] + ORIGINAL[key][end:])
        for leg in after['legs'][:2]:
            self.assertEqual(leg['state'], 'unconfirmed')
            self.assertIsNone(leg['source'])

    def test_forged_place_and_stale_route_are_not_eligible(self):
        case = deepcopy(rich.FIXTURES['cases']['matched'])
        case['source']['records'].append(RECORD)
        case['host_expected']['eligible_records'].append(RECORD)
        content = preview(REQUEST)[0]['content']
        for field in ('coordinate', 'address', 'amap_id', 'source'):
            altered = deepcopy(content)
            altered['items'][1]['place'][field] = ORIGINAL['items'][1]['place'][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                rich.validate(altered, case['source'], case['host_expected'])
        content['legs'][0] = dict(ORIGINAL['legs'][0], to_item_id=content['items'][1]['id'])
        with self.assertRaises(ValueError):
            rich.validate(content, case['source'], case['host_expected'])

    def test_typed_name_cannot_inherit_coordinates_or_tips(self):
        old = ORIGINAL['items'][0]
        name = dict(state='unconfirmed', text=old['place']['name_zh'])
        review, _ = preview(dict(REQUEST, item_id=old['id'], replacement=name, request_id='prep-text'))
        new = review['content']['items'][0]
        self.assertEqual(new['place']['state'], 'unconfirmed')
        for key in ('address', 'coordinate', 'coordinate_role', 'source', 'name_en_source', 'amap_id'):
            self.assertIsNone(new['place'][key])
        self.assertIsNone(new['tip'])
        self.assertEqual(new['reason_refs'], [])

    def test_only_explicitly_unlocked_stop_can_be_previewed(self):
        case = rich.FIXTURES['cases']['matched']
        for fixed in (dict(state='unknown'), dict(state='missing'), dict(state='uncertain', note='pending')):
            original = deepcopy(ORIGINAL)
            original['items'][1]['fixed'] = fixed
            with self.subTest(fixed=fixed), patch(__name__ + '.ORIGINAL', original):
                rich.validate(original, case['source'], case['host_expected'])
                with self.assertRaises(OpRejected) as refusal:
                    preview(dict(REQUEST, original_hash=digest(original)))
                self.assertEqual(refusal.exception.code, 'fixed')
        locked = rich.FIXTURES['cases']['protected_fixed']['content']
        with patch(__name__ + '.ORIGINAL', locked), self.assertRaises(OpRejected) as refusal:
            preview(dict(REQUEST, item_id='item-1', original_hash=digest(locked)))
        self.assertEqual(refusal.exception.code, 'fixed')

    def test_overlap_must_not_clear_the_original_slot(self):
        original = deepcopy(ORIGINAL)
        original['items'][1]['schedule']['start']['time']['value'] = '10:30'
        case = rich.FIXTURES['cases']['matched']
        rich.validate(original, case['source'], case['host_expected'])
        with patch(__name__ + '.ORIGINAL', original), self.assertRaises(Conflict):
            preview(dict(REQUEST, original_hash=digest(original)))

    def test_wrong_selection_no_implicit_downgrade(self):
        selection = REQUEST['replacement']
        for patch in (dict(owner='foreign'), dict(confirmed=True), dict(version='TRIP-manual-edit.1'),
                      dict(replacement=dict(selection, address='other')), dict(expected_version=True),
                      dict(replacement=dict(state='unconfirmed', text=' '))):
            with self.subTest(patch=patch), self.assertRaises(ValidationError):
                preview(dict(REQUEST, **patch))
        for patch in (dict(amap_id='other'), dict(source=dict(selection['source'], sha256='0' * 64))):
            with self.assertRaises(Denied):
                preview(dict(REQUEST, replacement=dict(selection, **patch)))
        with self.assertRaises(OpRejected):
            preview(REQUEST, protected=[REQUEST['item_id']])
        with self.assertRaises(OpRejected):
            preview(dict(REQUEST, item_id='missing'))
        with self.assertRaises(Conflict):
            preview(dict(REQUEST, conversation_id='lio-dialogue-' + 'b' * 32))

    def test_review_authority_and_conflict(self):
        review, _ = preview(REQUEST)
        accept = EXAMPLE['accept']
        self.assertEqual(check_choice(review, accept).kind, 'accept')
        with self.assertRaises(Denied):
            check_choice(review, accept, owner='foreign')
        for patch in (dict(version=4), dict(current=dict(ORIGINAL, title='drift')), dict(now=review['expires_at'])):
            with self.assertRaises(Conflict):
                check_choice(review, accept, **patch)
        for patch in (dict(status='rejected'), dict(marks=['user']), dict(request=dict(REQUEST, item_id='item-3')),
                      dict(content=dict(review['content'], title='altered'))):
            changed = dict(review, **patch)
            with self.assertRaises(Conflict):
                check_choice(changed, dict(accept, review_sha256=digest(changed)))
        for patch in (dict(proposal_id='other'), dict(candidate_hash='0' * 64)):
            with self.assertRaises(Conflict):
                check_choice(review, dict(accept, decision=dict(accept['decision'], **patch)))
        with self.assertRaises(Conflict):
            check_choice(review, dict(accept, review_sha256='0' * 64))

    def test_reject_and_replay(self):
        review, _ = preview(REQUEST)
        accept = EXAMPLE['accept']
        reject = dict(accept, decision=dict(accept['decision'], action_id='app-reject-9', kind='reject'))
        self.assertEqual(check_choice(review, reject).kind, 'reject')
        self.assertEqual(outcome(reject['decision'], dict(reject['decision'], trip_id=REQUEST['trip_id'],
                                                         committed_version=None)), 'rejected')
        receipt = EXAMPLE['receipt']
        raw = packed(accept)
        self.assertEqual(replay(raw, raw, receipt), 'saved')
        self.assertEqual(outcome(accept['decision'], None), 'unknown')
        with self.assertRaises(Conflict):
            replay(raw, packed(dict(accept, review_sha256='0' * 64)), receipt)
        for patch in (dict(kind='reject'), dict(action_id='other'), dict(candidate_hash='0' * 64)):
            with self.assertRaises(Conflict):
                outcome(dict(accept['decision'], **patch), receipt)

    def test_current_read_required_even_after_acceptance(self):
        review, _ = preview(REQUEST)
        trip = dict(trip_id=REQUEST['trip_id'], version=4, content=review['content'],
                    content_sha256=review['content_sha256'])
        detail = dict(version='TRIP-structured-read.3', request_id='00000000-0000-4000-8000-000000000004', trip=trip)
        receipt = EXAMPLE['receipt']
        head = (trip['trip_id'], 4, review['content_sha256'])
        self.assertTrue(can_publish(receipt, detail, head))
        self.assertFalse(can_publish(receipt, detail, (trip['trip_id'], 5, digest(ORIGINAL))))
        self.assertFalse(can_publish(None, detail, head))
        self.assertFalse(can_publish(receipt, detail, head, same_binding=False))
        self.assertFalse(can_publish(receipt, dict(detail, trip=None), head))
        for patch in (dict(version=5), dict(trip_id='other'), dict(content=ORIGINAL, content_sha256=digest(ORIGINAL))):
            self.assertFalse(can_publish(receipt, dict(detail, trip=dict(trip, **patch)), head))
        with self.assertRaises(Conflict):
            can_publish(dict(receipt, committed_version=5), detail, head)

    def test_undo_exact_previous_revision(self):
        undo = EXAMPLE['undo']
        review, _ = preview(REQUEST)
        check_undo(undo, EXAMPLE['receipt'], review)
        target = undo['target']
        for patch in (dict(trip_id='other'), dict(restore_hash='0' * 64), dict(original_hash='0' * 64)):
            with self.assertRaises(Conflict):
                check_undo(dict(undo, target=dict(target, **patch)), EXAMPLE['receipt'], review)
        with self.assertRaises(ValueError):
            history.validate(dict(undo, target=dict(target, restore_version=1)))

    def test_undo_requires_the_original_acceptance_and_its_own_action_id(self):
        review, _ = preview(REQUEST)
        undo, receipt = EXAMPLE['undo'], EXAMPLE['receipt']
        for change in (dict(action_id='other'), dict(proposal_id='other'), dict(candidate_hash='0' * 64),
                       dict(kind='reject', committed_version=None)):
            with self.subTest(change=change), self.assertRaises(Conflict):
                check_undo(undo, dict(receipt, **change), review)
        with self.assertRaises(Conflict):
            check_undo(undo, None, review)
        with self.assertRaises(Conflict):
            check_undo(undo, receipt, dict(review, marks=['user']))
        with self.assertRaises(Conflict):
            check_undo(dict(undo, action_id=receipt['action_id']), receipt, review)


if __name__ == '__main__':
    unittest.main(verbosity=2)
