"""Display C's original memory candidates and apply only an explicit Lio choice."""
import base64
import binascii
from hashlib import sha256
import json
import re

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from cj_memory.typed import TypedCommand
from cj_memory_jobs.candidate import CandidateAction
from cj_memory_jobs.codec import Conflict, Unavailable, job_identity
from cj_memory_jobs.postgres import encode
from cj_memory_jobs.publication_store import PublicationTransaction
from cj_memory_jobs.service import OperationWithheld
from cj_message.auth_boundary import AccessBlocked, IdentityChanged
from cj_message.demo_dialogue import message_id
from cj_message.domain import unique_fields

from .lio_dialogue_routes import _failure, _json
from .message_routes import BodyError, _read_body, _token


_TARGET_FIELDS = {'message_id', 'job_id', 'attempt_id', 'candidate_id', 'expected_candidate_version',
                  'expected_memory_epoch', 'kind', 'text', 'occurred_at'}
_REVIEW_CONTENT = ('kind', 'text', 'occurred_at')
_MAX_TARGET_BYTES = 262144


def _encode_target(value):
    return base64.urlsafe_b64encode(encode(value)).decode().rstrip('=')


def _decode_target(token):
    if (type(token) is not str or not 0 < len(token) <= _MAX_TARGET_BYTES
            or re.fullmatch(r'[A-Za-z0-9_-]+', token) is None):
        raise ValueError('invalid memory target')
    try:
        raw = base64.b64decode(token + '=' * (-len(token) % 4), altchars=b'-_', validate=True)
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (binascii.Error, UnicodeError) as error:
        raise ValueError('invalid memory target') from error
    if (type(value) is not dict or value.keys() != _TARGET_FIELDS or token != _encode_target(value)
            or value['kind'] not in ('fact', 'preference')):
        raise ValueError('invalid memory target')
    message_id(value['message_id'])
    return value


def _action(action_id, operation, target):
    value = {key: target[key] for key in _TARGET_FIELDS - {'message_id', *_REVIEW_CONTENT}}
    internal_id = 'lio-memory-' + sha256(job_identity(action_id).encode()).hexdigest()
    value.update(version='MEMORY-CANDIDATE@1', action_id=internal_id,
                 operation='confirm' if operation == 'remember' else 'reject')
    if operation == 'remember':
        value.update({key: target[key] for key in _REVIEW_CONTENT})
        value.update(extent='long_term', context=None)
    original = encode(value)
    CandidateAction.parse(original)
    return internal_id, original


def _tags(projected, mid):
    for candidate in projected['candidates']:
        target = _encode_target(dict(
            message_id=mid, **candidate['review'],
            candidate_id=candidate['candidate_id'], expected_candidate_version=candidate['version'],
            expected_memory_epoch=projected['memory_epoch'],
            **{key: candidate[key] for key in _REVIEW_CONTENT}))
        yield dict(id=candidate['candidate_id'], kind=candidate['kind'], text=candidate['text'], target=target)


def memory_prefilter():
    import os
    value = os.environ.get('CJ_LIO_MEMORY_PREFILTER', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit Lio memory prefilter 0 or 1 required')
    return value == '1'


class LioMemoryCards:
    """Mount only with a trusted C reader that accepts original Lio Travel messages."""

    def __init__(self, collection, read_current, consent=None, read_present=None):
        self.collection = collection
        self.read_current = read_current
        # Optional page-level reader (DemoCandidates.messages_with_candidates): message IDs that can have a tag.
        self.read_present = read_present
        # #1970: the account's consent record, set by the composition root. With CJ_LIO_MEMORY_CONSENT_REQUIRED
        # on, a store that is missing counts as no consent.
        self.consent = consent

    def used_titles(self, scope, item_ids, *, checked=False):
        """`{item_id: title}` of the memories an answer used that are still active with a valid source (#2001, M-3).

        Relation to consent (#1970): with the consent switch on, an account that is not granted now gets nothing, the
        same refusal `project` makes (`checked=True`: the caller already asked `used_allowed` for this page); items remembered earlier are still not shown after a withdrawal. A reader that is
        not mounted, or any failure, gives `{}`: the row simply has no `used`.
        """
        reader = getattr(self.collection, 'titles', None)
        if reader is None or not (checked or self.used_allowed(scope)):
            return {}
        return reader(scope, list(item_ids))

    def used_allowed(self, scope):
        """False while the consent switch is on and the account is not granted (never chosen, or withdrawn), and for a
        formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (#3019: answers from before the switch show no
        used titles either). Switch off: the pool roster is not read."""
        from .signin_pool_memory import memory_off
        if memory_off(scope):
            return False
        from .lio_memory_consent import consent_required
        return not (consent_required() and (self.consent is None or not self.consent.granted(scope)))

    def present(self, context, token):
        """Message IDs that may carry memory tags on this page, or None to project every message as before.

        CJ_LIO_MEMORY_PREFILTER=1 (default off) with a mounted page reader: one candidate query per page instead of a
        full projection (and its own admission checks and connections) for every completed message. A message outside
        the returned set would have projected to None anyway.
        """
        from .lio_memory_consent import consent_required
        if self.read_present is None or not memory_prefilter():
            return None
        if consent_required() and (self.consent is None or not self.consent.granted(context.scope)):
            return frozenset()
        return self.read_present(context, token)

    def project(self, context, token, mid, run_id=None):
        from .lio_memory_consent import consent_required
        from .signin_pool_memory import memory_off
        if memory_off(context.scope) or (
                consent_required() and (self.consent is None or not self.consent.granted(context.scope))):
            # No consent, or consent withdrawn: no suggestion is shown, and none can be accepted or
            # dismissed (`decide` only acts on what this returns). #3019: a formal sign-in pool account while
            # CJ_SIGNIN_POOL_MEMORY_OFF is on is refused the same way (an accept is the same 409); off, nothing is read.
            return None
        stored = context.query_lio_message(mid)
        if stored is None or run_id is not None and run_id != stored.receipt.run_id:
            raise Unavailable('original Lio memory message unavailable')
        projected = self.read_current(context, token, mid, stored.receipt.run_id)
        if projected is None:
            return None
        tags = list(_tags(json.loads(projected), mid))
        return dict(tags=tags) if tags else None

    def _decision_exists(self, token, internal_id, original, target):
        def query(context):
            repository, _, guard = self.collection._binding(context, token)
            with repository.transaction() as memory:
                tx = PublicationTransaction(memory)
                tx.require_live()
                old = tx.decision(internal_id)
                if old is not None:
                    if old[0] != original:
                        raise Conflict('original Lio memory choice changed')
                    # C retains the previous approved source and its origin, even
                    # when the candidate was dismissed or a new source confirmed.
                    proof = tx.cur.execute(
                        """SELECT s.approved_input,o.origin_refs
                        FROM cj_memory_history_candidate_action a
                        JOIN cj_memory_source s ON (s.scope,s.source_id)=(a.scope,a.previous_source_id)
                        JOIN cj_memory_history_origin o ON (o.scope,o.source_id,o.item_id,o.job_id,o.attempt_id)
                            =(a.scope,a.previous_source_id,a.candidate_id,a.job_id,a.attempt_id)
                        WHERE a.scope=%s AND a.action_id=%s""",
                        (tx.scope, internal_id)).fetchone()
                    if proof is None:
                        raise Unavailable('original Lio memory choice proof unavailable')
                    raw, origins = proof
                    reviewed = TypedCommand.parse(bytes(raw))
                    if ({ref['message_id'] for ref in origins} != {target['message_id']}
                            or (reviewed.kind, reviewed.text, reviewed.occurred_at)
                            != tuple(target[key] for key in _REVIEW_CONTENT)):
                        raise Conflict('original Lio memory suggestion changed')
                guard('candidate_receipt')
                return old is not None

        return self.collection.boundary.with_history_context(token, query)

    def decide(self, token, request, *, read_only=False):
        action_id, operation, encoded = request['action_id'], request['operation'], request['target']
        target = _decode_target(encoded)
        internal_id, original = _action(action_id, operation, target)
        decided = self._decision_exists(token, internal_id, original, target)
        if not decided and not read_only:
            current = self.collection.boundary.with_history_context(
                token, lambda context: self.project(context, token, target['message_id']))
            if current is None or not any(tag['target'] == encoded for tag in current['tags']):
                raise Conflict('original Lio memory suggestion changed')
            try:
                self.collection.apply_candidate(token, original)
            except OperationWithheld:
                pass  # Reconcile the original through the same read-only proof.
            decided = self._decision_exists(token, internal_id, original, target)
        status = 'pending'
        if decided:
            status = 'remembered' if operation == 'remember' else 'dismissed'
        return dict(version='LIO-memory-action-receipt.1', action_id=action_id, status=status)


def register_lio_memory_routes(app, memory_cards):
    async def invoke(request, *, read_only):
        token = _token(request)
        if token is None:
            return _failure(401)
        if request.scope['query_string']:
            return _failure(400)
        try:
            raw = await _read_body(request, _MAX_TARGET_BYTES + 4096)
            value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
            if (type(value) is not dict or value.keys() != {'version', 'action_id', 'operation', 'target'}
                    or value['version'] != 'LIO-memory-action.1'
                    or value['operation'] not in ('remember', 'dismiss')):
                raise ValueError('invalid Lio memory choice')
            return _json(await run_in_threadpool(memory_cards.decide, token, value, read_only=read_only))
        except BodyError as error:
            return _failure(error.status)
        except (ValueError, UnicodeError, RecursionError):
            return _failure(400)
        except Conflict:
            return _failure(409)
        except (AccessBlocked, IdentityChanged):
            return _failure(403)
        except Exception:
            return _failure(503)

    @app.post('/v1/lio/memory/actions')
    async def decide(request: Request):
        return await invoke(request, read_only=False)

    @app.post('/v1/lio/memory/receipt')
    async def receipt(request: Request):
        # This route is read-only. The original target is carried in the body,
        # not the URL, because it includes the exact text the user reviewed.
        return await invoke(request, read_only=True)
