"""Offline #1723 / #2136 vectors. No route, persistence, supplier or authority."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from referencing.jsonschema import DRAFT202012

from cj_strict_json import reject_duplicates
from cj_trip.confirmation import ConfirmationSigner
from cj_trip.domain import Action, Conflict, Denied, Proposal, ProposalDetail, packed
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
REGISTRY = REGISTRY.with_resource(SCHEMA['$id'], DRAFT202012.create_resource(SCHEMA))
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


def outcome(choice, receipt, request=REQUEST):
    """Receipt fields only. Client recovery also requires the original and terminal Review."""
    if receipt is None:
        return 'unknown'
    RECEIPT.validate(receipt)
    version = request['expected_version'] + 1 if choice['kind'] == 'accept' else None
    if packed(receipt) != packed(dict(choice, trip_id=request['trip_id'], committed_version=version)):
        raise Conflict('wrong original receipt')
    return 'saved' if version is not None else 'rejected'


def replay(original, incoming, receipt):
    if original != incoming:
        raise Conflict('action ID input conflict')
    return outcome(decode(original)['decision'], receipt)


def read_preparation(method, status, traces, raw):
    """Offline preparation response. The trace never enters the stored Review."""
    if not 0 < len(raw) <= 2_000_000:
        raise ValueError('response size')
    body = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate field'))
    if type(body) is not dict or len(traces) != 1 or body.get('request_id') != traces[0]:
        raise ValueError('one matching server trace required')
    checker = FormatChecker()
    if status != 200:
        if not 400 <= status <= 599:
            raise ValueError('unexpected status')
        Draft202012Validator({'$ref': API_URI + '#/components/schemas/ErrorResponse'},
                             registry=REGISTRY, format_checker=checker).validate(body)
        if status == 409:
            raise Conflict('preserve original conflict')
        raise Denied('no preparation evidence')
    name = {'POST': 'PreparationResponse', 'GET': 'PreparationQueryResponse'}[method]
    Draft202012Validator({'$ref': SCHEMA['$id'] + '#/$defs/' + name},
                         registry=REGISTRY, format_checker=checker).validate(body)
    if raw != packed(body):
        raise ValueError('canonical preparation response required')
    if body['review'] is None:
        return None
    if type(body['review']['request']['expected_version']) is not int:
        raise ValueError('integer version required')
    return packed(body['review'])


def server_readback(*, owner, bindings, source_held, original_decision, issued, receipt_input, receipt, status):
    """Synthetic protected store only. Never send the private evidence or sign again on lookup."""
    if owner != OWNER or source_held is not True or len(bindings) != 1:
        raise Denied('no unique protected origin')
    if None in (original_decision, issued, receipt_input, receipt):
        raise Denied('missing atomic record')
    proposal, pending = bindings[0]
    review = decode(pending)
    envelope = decode(original_decision)
    choice = envelope['decision']
    if (review['status'] != 'pending' or review['request'] != REQUEST
            or proposal.trip_id != REQUEST['trip_id'] or proposal.expected_version != REQUEST['expected_version']
            or proposal.basis_version != 'trip-stop-replace.1' or review['content_sha256'] != digest(review['content'])
            or review['proposal_id'] != proposal.proposal_id or review['candidate_hash'] != proposal.digest(owner)
            or review['expires_at'] != proposal.expires_at or packed(review['content']) != proposal.content
            or envelope['review_sha256'] != sha256(pending).hexdigest()
            or choice['proposal_id'] != review['proposal_id'] or choice['candidate_hash'] != review['candidate_hash']
            or not issued.confirmation_ref.startswith('tc1.') or issued.raw() != receipt_input
            or issued != Action(**choice, confirmation_ref=issued.confirmation_ref)):
        raise Conflict('inconsistent stored decision')
    result = outcome(choice, receipt)
    if status != ('accepted' if result == 'saved' else 'rejected'):
        raise Conflict('inconsistent terminal status')
    return packed(dict(review, status=status)), receipt


def recover(*, request, original, pending, decision, action_id, terminal, receipt, same_binding, prior_conflict):
    """Client evidence only. A historical match is not a current Trip or an undo grant."""
    if same_binding is not True or prior_conflict is not False:
        return 'blocked'
    if None in (request, original, pending, decision, terminal, receipt):
        return 'unknown'
    prepare, review, envelope = map(decode, (request, pending, decision))
    choice = envelope['decision']
    if (choice['action_id'] != action_id or review['status'] != 'pending' or packed(review['request']) != request
            or prepare['original_hash'] != sha256(original).hexdigest()
            or review['content_sha256'] != digest(review['content'])
            or envelope['review_sha256'] != sha256(pending).hexdigest()
            or choice['proposal_id'] != review['proposal_id'] or choice['candidate_hash'] != review['candidate_hash']):
        return 'blocked'
    status = 'accepted' if choice['kind'] == 'accept' else 'rejected'
    if packed(dict(review, status=status)) != terminal:
        return 'blocked'
    outcome(choice, receipt, prepare)
    return 'historical-' + status


def can_publish(receipt, detail, head, *, same_binding=True):
    """Current snapshot check only, after historical acceptance has been established."""
    if not same_binding or outcome(EXAMPLE['accept']['decision'], receipt) != 'saved':
        return False
    return matches_current(receipt, detail, head, preview(REQUEST)[0])


def matches_current(receipt, detail, head, review):
    rich.validate_read(detail)
    trip = detail['trip']
    expected = (receipt['trip_id'], receipt['committed_version'], review['content_sha256'])
    return trip is not None and head == expected == (trip['trip_id'], trip['version'], trip['content_sha256'])


def check_undo(undo, receipt, review, *, accepted=EXAMPLE['accept'], original=packed(ORIGINAL)):
    """Undo target check only, after recovery and current snapshot checks."""
    history.validate(undo)
    request = review['request']
    if outcome(accepted['decision'], receipt, request) != 'saved' or digest(review) != accepted['review_sha256']:
        raise Conflict('original acceptance required')
    if undo['action_id'] == receipt['action_id']:
        raise Conflict('undo requires a separate action ID')
    target = undo['target']
    if (target['restore_hash'] != sha256(original).hexdigest() or undo['conversation_id'] != request['conversation_id']
            or target['trip_id'] != receipt['trip_id']
            or target['expected_version'] != receipt['committed_version']
            or target['original_hash'] != review['content_sha256'] or target['restore_hash'] != request['original_hash']
            or target['content_version'] != 'structured.4' or target['restore_content_version'] != 'structured.4'):
        raise Conflict('wrong undo target')


def recovered_current(client, detail, head, *, undo=None):
    """Only the joint recovery path may advance the fixed accept example to these two checks."""
    if recover(**client) != 'historical-accepted':
        return False
    review = decode(client['pending'])
    if not matches_current(client['receipt'], detail, head, review):
        return False
    if undo is not None:
        check_undo(undo, client['receipt'], review, accepted=decode(client['decision']), original=client['original'])
    return True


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


class RecoveryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        review, proposal = preview(REQUEST)
        cls.review = review
        cls.trace = '00000000-0000-4000-8000-000000000001'
        cls.response = dict(request_id=cls.trace, review=review)
        decision = EXAMPLE['accept']
        issued = check_choice(review, decision)
        cls.archive = dict(owner=OWNER, bindings=[(proposal, packed(review))], source_held=True,
                           original_decision=packed(decision), issued=issued, receipt_input=issued.raw(),
                           receipt=EXAMPLE['receipt'], status='accepted')
        terminal, receipt = server_readback(**cls.archive)
        cls.client = dict(request=packed(REQUEST), original=packed(ORIGINAL), pending=packed(review),
                          decision=packed(decision), action_id=issued.action_id, terminal=terminal, receipt=receipt,
                          same_binding=True, prior_conflict=False)

    def test_attempt_trace_never_changes_the_original_review(self):
        missing = EXAMPLE['preparation_not_observed']
        for method, trace in (('POST', self.trace), ('GET', missing['request_id'])):
            raw = packed(dict(self.response, request_id=trace))
            inner = read_preparation(method, 200, [trace], raw)
            self.assertEqual(inner, self.client['pending'])
            self.assertEqual(sha256(inner).hexdigest(), EXAMPLE['accept']['review_sha256'])
            self.assertEqual(decode(inner)['request']['request_id'], 'prep-9')
        self.assertIsNone(read_preparation('GET', 200, [missing['request_id']], packed(missing)))

    def test_invalid_envelopes_never_mean_not_observed(self):
        trace, body = self.trace, self.response
        for headers, value in (([], body), ([trace, trace], body), ([trace], None), ([trace], self.review),
                               ([trace], dict(request_id=trace)), ([trace], dict(body, extra=True)),
                               ([trace], dict(body, request_id='00000000-0000-4000-8000-000000000002')),
                               (['prep-9'], dict(body, request_id='prep-9')),
                               ([trace], dict(body, review=dict(self.review, request_id=trace)))):
            with self.assertRaises((ValueError, ValidationError)):
                read_preparation('GET', 200, headers, packed(value))
        with self.assertRaises(ValidationError):
            read_preparation('POST', 200, [trace], packed(dict(body, review=None)))
        with self.assertRaises(ValueError):
            read_preparation('GET', 200, [trace], b'{"review":null,"review":null,"request_id":"' + trace.encode() + b'"}')

    def test_base_errors_cannot_grant_a_retry(self):
        for status, name, failure in ((409, 'conflict', Conflict), (503, 'unknown', Denied)):
            body = json.loads((HERE.parent / 'api/examples' / (name + '.json')).read_bytes())
            with self.assertRaises(failure):
                read_preparation('POST', status, [body['request_id']], packed(body))
            for key in ('outcome', 'recovery'):
                bad = dict(body, error=dict(body['error'], **{key: 'unexpected'}))
                with self.assertRaises(ValidationError):
                    read_preparation('POST', status, [body['request_id']], packed(bad))

    def test_host_withholds_unproven_associations(self):
        for change in (dict(owner='foreign'), dict(source_held=False), dict(bindings=[]),
                       dict(bindings=self.archive['bindings'] * 2), dict(original_decision=None),
                       dict(issued=None), dict(receipt_input=None), dict(receipt=None)):
            with self.assertRaises(Denied):
                server_readback(**dict(self.archive, **change))
        other = dict(EXAMPLE['accept'], review_sha256='0' * 64)
        for change in (dict(original_decision=packed(other)), dict(receipt_input=b'other'), dict(status='rejected')):
            with self.assertRaises(Conflict):
                server_readback(**dict(self.archive, **change))

    def test_joint_readback_for_both_decisions(self):
        trace = EXAMPLE['preparation_not_observed']['request_id']
        body = packed(dict(request_id=trace, review=json.loads(self.client['terminal'])))
        raw = read_preparation('GET', 200, [trace], body)
        self.assertEqual(recover(**dict(self.client, terminal=raw)), 'historical-accepted')
        choice = dict(EXAMPLE['accept']['decision'], action_id='app-reject-9', kind='reject')
        reject = dict(EXAMPLE['accept'], decision=choice)
        issued = check_choice(self.review, reject)
        archive = dict(self.archive, original_decision=packed(reject), issued=issued, receipt_input=issued.raw(),
                       status='rejected', receipt=dict(choice, trip_id=REQUEST['trip_id'], committed_version=None))
        terminal, receipt = server_readback(**archive)
        client = dict(self.client, decision=packed(reject), action_id=issued.action_id, terminal=terminal, receipt=receipt)
        self.assertEqual(recover(**client), 'historical-rejected')

    def test_no_publish_or_undo_on_a_receipt_alone(self):
        head = (REQUEST['trip_id'], 4, self.review['content_sha256'])
        trip = dict(trip_id=head[0], version=head[1], content_sha256=head[2], content=self.review['content'])
        detail = dict(version='TRIP-structured-read.3', request_id=self.trace, trip=trip)
        for undo in (None, EXAMPLE['undo']):
            self.assertTrue(recovered_current(self.client, detail, head, undo=undo))
            self.assertFalse(recovered_current(self.client, detail, (head[0], 5, head[2]), undo=undo))
            for change in (dict(prior_conflict=True), dict(prior_conflict=None), dict(same_binding=False),
                           dict(pending=None), dict(decision=None), dict(terminal=None), dict(receipt=None)):
                self.assertFalse(recovered_current(dict(self.client, **change), detail, head, undo=undo))

    def test_lost_conflict_cannot_credit_another_display(self):
        # Only the original was issued. This altered local input never becomes a second valid server review.
        changed = dict(self.review, marks=['user'])
        other = packed(dict(EXAMPLE['accept'], review_sha256=digest(changed)))
        for change in (dict(prior_conflict=True), dict(same_binding=False), dict(action_id='other'),
                       dict(decision=other), dict(pending=packed(changed), decision=other),
                       dict(original=b'other'), dict(request=packed(dict(REQUEST, request_id='other')))):
            self.assertEqual(recover(**dict(self.client, **change)), 'blocked')
        for key in ('request', 'original', 'pending', 'decision', 'terminal', 'receipt'):
            self.assertEqual(recover(**dict(self.client, **{key: None})), 'unknown')
        for change in (dict(status='pending'), dict(status='rejected'), dict(status='expired'),
                       dict(marks=['user']), dict(expires_at=self.review['expires_at'] + 1)):
            altered = packed(dict(json.loads(self.client['terminal']), **change))
            self.assertEqual(recover(**dict(self.client, terminal=altered)), 'blocked')


if __name__ == '__main__':
    unittest.main(verbosity=2)
