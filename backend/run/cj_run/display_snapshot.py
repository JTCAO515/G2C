"""Protected original-message RUN display read; no route, dispatch or write API.

Consumes MESSAGE bf79's real synchronous context and a trusted host RUN resolver.
No caller run ID/scope, cached admission boolean or second principal is accepted.
"""
from cj_strict_json import compact
from contextlib import nullcontext
from dataclasses import dataclass
import inspect
import json
from cj_message.auth_boundary import Boundary, HistoryReadContext
from .core import Binding


class SnapshotUnavailable(Exception):
    pass


class SnapshotChanged(SnapshotUnavailable):
    pass


class RunSnapshotAdvanced(SnapshotChanged):
    """The original RUN appended events while the projection was withheld."""


class SnapshotTooLarge(SnapshotUnavailable):
    pass


@dataclass(frozen=True)
class DisplaySnapshotConfiguration:
    max_text_bytes: int
    max_response_bytes: int

    def __post_init__(self):
        if any(type(n) is not int or n < 1 for n in (self.max_text_bytes, self.max_response_bytes)):
            raise ValueError('explicit positive display byte limits required')


def _checked_recovery(repository, binding):
    result = repository.recover(binding)
    state, cursor = result.state, result.cursor
    if state.binding != binding or cursor.binding != binding:
        raise SnapshotUnavailable('invalid RUN snapshot boundary')
    # Transaction.get reconstructs text from events and checks stored status/sequence.
    # Keep source binding here; trust the repository's validated projection.
    return result


def _encode_snapshot(state, configuration):
    if len(state.text.encode('utf-8')) > configuration.max_text_bytes:
        raise SnapshotTooLarge('stored display text exceeds configured bound')
    b = state.binding
    payload = {
        'conversation_id': b.conversation_id, 'generation': b.generation,
        'message_id': b.message_id, 'run_id': b.run_id, 'message_sequence': b.message_sequence,
        'status': state.status, 'event_highwater': state.sequence,
        'text': state.text, 'text_state': 'complete' if state.status == 'completed' else 'partial',
    }
    encoded = compact(payload)
    if len(encoded) > configuration.max_response_bytes:
        raise SnapshotTooLarge('encoded display snapshot exceeds configured bound')
    return encoded


class DisplaySnapshotReader:
    def __init__(self, message_boundary, resolve_run_repository, *, configuration):
        if (type(message_boundary) is not Boundary or resolve_run_repository is None
                or type(configuration) is not DisplaySnapshotConfiguration):
            raise ValueError('fixed MESSAGE boundary, trusted resolver and explicit configuration required')
        self.message_boundary = message_boundary
        self.resolve_run_repository = resolve_run_repository
        self.configuration = configuration

    def read(self, token: str, message_id: str) -> bytes:
        """Return bounded UTF-8 JSON only after protected owner callback succeeds.

        The host resolver signature is (trusted_principal, trusted_scope). Its
        environment is server configuration, never a request argument. Return a
        repository exposing the existing scope/recover(binding) interface.
        """
        return self.read_projected(token, message_id, lambda encoded: encoded)

    def read_batch(self, pairs, *, scope_lease=None) -> dict:
        """Batched display snapshot read for `RunEventsBatchPoller` (/v1/run-events).

        Strictly isolates distinct bearer tokens: each token enters its own optional
        `scope_lease()` (e.g. per-tenant `retirement_read_operation(purpose='sse_snapshot')`)
        and its own protected `message_boundary.with_history_context(token, ...)`, shares one
        context/repository lookup across multiple message_ids of that same token, and uses
        `recover_many` when the repository exposes it. Per-pair failures are returned as
        exception values keyed by `(token, message_id)` so one failing tenant or message never
        affects others.
        """
        return self._read_batch(pairs, travel=False, scope_lease=scope_lease)

    def read_travel_events_batch(self, pairs, *, scope_lease=None) -> dict:
        """Batched travel-events snapshot read for `RunEventsBatchPoller` (/v2/run-events).

        Enforces the exact `travel=True` and `MESSAGE-send.2` boundary of `read_travel_events`.
        """
        return self._read_batch(pairs, travel=True, scope_lease=scope_lease)

    def _read_batch(self, pairs, *, travel: bool, scope_lease=None) -> dict:
        grouped = {}
        for token, message_id in pairs:
            mids = grouped.setdefault(token, [])
            if message_id not in mids:
                mids.append(message_id)
        results = {}
        configuration = self.configuration

        def encode_one(state, original, reference=None):
            if travel and reference.message_version != 'MESSAGE-send.2':
                raise SnapshotUnavailable('travel stream requires original send.2')
            return _encode_snapshot(state, configuration)

        for token, mids in grouped.items():
            lease_cm = scope_lease() if scope_lease is not None else nullcontext()
            if len(mids) == 1:
                mid = mids[0]
                try:
                    with lease_cm:
                        results[(token, mid)] = (
                            self.read_travel_events(token, mid) if travel else self.read(token, mid)
                        )
                except Exception as error:
                    results[(token, mid)] = error
                continue

            def group_operation(ctx, *, _mids=mids):
                if type(ctx) is not HistoryReadContext:
                    raise SnapshotUnavailable('MESSAGE context unavailable')
                principal, scope = ctx.principal, ctx.scope
                query = ctx.query_travel_message if travel else ctx.query_message
                group_out = {}
                valid_entries = []
                for mid in _mids:
                    if type(mid) is not str or not mid.strip():
                        group_out[mid] = ValueError('original message ID required')
                        continue
                    try:
                        record = query(mid)
                        if record is None:
                            raise SnapshotUnavailable('original message unavailable')
                        original = record.stored if travel else record
                        r = original.receipt
                        binding = Binding(scope, r.conversation_id, r.generation, r.message_id, r.run_id, r.sequence)
                        valid_entries.append((mid, record, original, binding))
                    except Exception as error:
                        group_out[mid] = error
                if not valid_entries:
                    return group_out

                repository = self.resolve_run_repository(principal, scope)
                if ctx.principal != principal or ctx.scope != scope or repository.scope != scope:
                    raise SnapshotChanged('original source changed')

                use_many = callable(getattr(repository, 'recover_many', None))
                if use_many:
                    bindings = [entry[3] for entry in valid_entries]
                    first_map = repository.recover_many(bindings)
                    encoded_entries = []
                    for mid, record, original, binding in valid_entries:
                        try:
                            if query(mid) != record:
                                raise SnapshotChanged('original source changed')
                            first = first_map[binding]
                            if isinstance(first, BaseException):
                                raise first
                            if first.state.binding != binding or first.cursor.binding != binding:
                                raise SnapshotUnavailable('invalid RUN snapshot boundary')
                            if first.state.scoped_result is not None:
                                raise SnapshotUnavailable('scoped result requires appended read version')
                            encoded = (
                                encode_one(first.state, original, record.reference)
                                if travel else encode_one(first.state, original)
                            )
                            if type(encoded) is not bytes:
                                if inspect.iscoroutine(encoded):
                                    encoded.close()
                                raise SnapshotUnavailable('projection must return materialized bytes')
                            if len(encoded) > configuration.max_response_bytes:
                                raise SnapshotTooLarge('projected envelope exceeds configured bound')
                            encoded_entries.append((mid, record, binding, first, encoded))
                        except Exception as error:
                            group_out[mid] = error
                    if encoded_entries:
                        final_map = repository.recover_many([entry[2] for entry in encoded_entries])
                        for mid, record, binding, first, encoded in encoded_entries:
                            try:
                                if ctx.principal != principal or ctx.scope != scope or repository.scope != scope:
                                    raise SnapshotChanged('original source changed')
                                final = final_map[binding]
                                if isinstance(final, BaseException):
                                    raise final
                                if final.state.binding != binding or final.cursor.binding != binding:
                                    raise SnapshotUnavailable('invalid RUN snapshot boundary')
                                if final.state != first.state or final.cursor != first.cursor:
                                    if (final.cursor.epoch == first.cursor.epoch
                                            and final.cursor.after == first.cursor.after
                                            and final.state.usage == first.state.usage
                                            and final.state.sequence > first.state.sequence
                                            and final.state.events[:first.state.sequence] == first.state.events):
                                        if query(mid) != record:
                                            raise SnapshotChanged('original source changed')
                                        raise RunSnapshotAdvanced('RUN changed during snapshot projection')
                                    raise SnapshotChanged('RUN changed during snapshot projection')
                                if query(mid) != record:
                                    raise SnapshotChanged('original source changed')
                                group_out[mid] = encoded
                            except Exception as error:
                                group_out[mid] = error
                else:
                    for mid, record, original, binding in valid_entries:
                        try:
                            if (ctx.principal != principal or ctx.scope != scope or repository.scope != scope
                                    or query(mid) != record):
                                raise SnapshotChanged('original source changed')
                            first = _checked_recovery(repository, binding)
                            if first.state.scoped_result is not None:
                                raise SnapshotUnavailable('scoped result requires appended read version')
                            encoded = (
                                encode_one(first.state, original, record.reference)
                                if travel else encode_one(first.state, original)
                            )
                            if type(encoded) is not bytes:
                                if inspect.iscoroutine(encoded):
                                    encoded.close()
                                raise SnapshotUnavailable('projection must return materialized bytes')
                            if len(encoded) > configuration.max_response_bytes:
                                raise SnapshotTooLarge('projected envelope exceeds configured bound')
                            final = _checked_recovery(repository, binding)
                            if final.state != first.state or final.cursor != first.cursor:
                                if (final.cursor.epoch == first.cursor.epoch
                                        and final.cursor.after == first.cursor.after
                                        and final.state.usage == first.state.usage
                                        and final.state.sequence > first.state.sequence
                                        and final.state.events[:first.state.sequence] == first.state.events):
                                    if (ctx.principal != principal or ctx.scope != scope
                                            or repository.scope != scope or query(mid) != record):
                                        raise SnapshotChanged('original source changed')
                                    raise RunSnapshotAdvanced('RUN changed during snapshot projection')
                                raise SnapshotChanged('RUN changed during snapshot projection')
                            if (ctx.principal != principal or ctx.scope != scope or repository.scope != scope
                                    or query(mid) != record):
                                raise SnapshotChanged('original source changed')
                            group_out[mid] = encoded
                        except Exception as error:
                            group_out[mid] = error
                return group_out

            try:
                with lease_cm:
                    per_mid = self.message_boundary.with_history_context(token, group_operation)
                for mid in mids:
                    results[(token, mid)] = per_mid[mid]
            except Exception as error:
                for mid in mids:
                    results[(token, mid)] = error
        return results

    def read_projected(self, token: str, message_id: str, project) -> bytes:
        """Run a trusted synchronous bytes-to-bytes wire projection under the owner guard.

        project receives only the verified nine-field JSON bytes, never context,
        State, repository or USAGE. It must validate/encode the final host envelope
        before returning. No envelope construction is permitted after this method.
        """
        if type(message_id) is not str or not message_id.strip():
            raise ValueError('original message ID required')
        if project is None:
            raise ValueError('trusted synchronous projection required')
        configuration = self.configuration
        return self._read_materialized(token, message_id,
            lambda state, original: project(_encode_snapshot(state, configuration)))

    def read_draft_status(self, token, message_id, request_id):
        """Versioned independent draft outcome, encoded before all final guards."""
        return self._read_draft_status(token,message_id,request_id,version=1)

    def read_draft_status_v2(self, token, message_id, request_id):
        return self._read_draft_status(token,message_id,request_id,version=2)

    def read_draft_status_v3(self, token, message_id, request_id):
        return self._read_draft_status(token,message_id,request_id,version=3)

    def read_edit_display(self,token,message_id,request_id):
        return self._context_display(token,message_id,request_id,formal=True,edit=True)

    def read_draft_status_v5(self,token,message_id,request_id):
        return self._read_draft_status(token,message_id,request_id,version=5)

    def read_draft_status_v6(self,token,message_id,request_id):
        return self._read_draft_status(token,message_id,request_id,version=6)

    def read_result_display(self,token,message_id,request_id):
        return self._context_display(token,message_id,request_id,formal=True,edit=True,results=True)

    def read_trip_display(self,token,message_id,request_id):
        return self._context_display(token,message_id,request_id,formal=True)

    def read_history_display(self,token,message_id,request_id):
        def encode(state,original,history):
            return compact(dict(request_id=request_id,version='RUN-display.6',
                snapshot=json.loads(_encode_snapshot(state,self.configuration)),
                reference=history.reference,source_state=history.source_state))
        return self._read_materialized(token,message_id,encode,history=True)

    def read_draft_status_v4(self,token,message_id,request_id):
        return self._read_draft_status(token,message_id,request_id,version=4)

    def read_travel_display(self,token,message_id,request_id):
        return self._context_display(token,message_id,request_id,formal=False)

    def read_travel_events(self, token, message_id):
        def encode(state, original, reference):
            if reference.message_version != 'MESSAGE-send.2':
                raise SnapshotUnavailable('travel stream requires original send.2')
            return _encode_snapshot(state, self.configuration)
        return self._read_materialized(token, message_id, encode, travel=True)

    def _context_display(self,token,message_id,request_id,*,formal,edit=False,results=False):
        def encode(state,original,reference):
            value=dict(request_id=request_id,version='RUN-display.5' if results else 'RUN-display.4' if edit else 'RUN-display.3' if formal else 'RUN-display.2',
                snapshot=json.loads(_encode_snapshot(state,self.configuration)),reference=reference.public_value())
            if results:
                from .scoped_result import descriptor
                value['scoped_result']=descriptor(state,original)
            return compact(value)
        return self._read_materialized(token,message_id,encode,travel=True,formal=formal,edit=edit,results=results)

    def _read_draft_status(self, token, message_id, request_id, *, version):
        def encode(state, original, reference=None):
            if version == 1 and (state.draft_outcome == 'budget_exhausted' or state.budget_exhausted_stage != 'none'):
                raise SnapshotUnavailable('budget result requires version 2')
            command = json.loads(original.raw)
            requested = command['creation_intent'] == 'consider_trip' or version>=5 and command.get('modification_intent')=='propose_scoped_edit'
            published = state.trip_proposal_published
            if not requested and (published or state.draft_outcome is not None):
                raise SnapshotUnavailable('draft evidence contradicts original message')
            outcome = ('not_requested' if not requested else
                       state.scoped_result[0] if version==6 and state.scoped_result is not None else
                       state.draft_outcome if state.draft_outcome is not None else
                       'published' if published else 'not_recorded')
            b = state.binding
            payload = dict(request_id=request_id, version=f'RUN-draft-status.{version}',
                conversation_id=b.conversation_id, generation=b.generation,
                message_id=b.message_id, run_id=b.run_id, message_sequence=b.message_sequence,
                run_status=state.status, event_highwater=state.sequence, draft_outcome=outcome)
            if version >= 2: payload['budget_exhausted_stage']=state.budget_exhausted_stage
            if version >= 3: payload['reference']=reference.public_value()
            if version==6:
                from .scoped_result import descriptor
                payload['scoped_result']=descriptor(state,original)
            return compact(payload)
        return self._read_materialized(token, message_id, encode,travel=version>=3,formal=version>=4,edit=version>=5,results=version==6)

    def _read_materialized(self, token, message_id, encode, *, travel=False, formal=False, edit=False,results=False,history=False):
        if type(message_id) is not str or not message_id.strip():
            raise ValueError('original message ID required')
        configuration = self.configuration  # Freeze bounds for this read.

        def operation(ctx):
            if type(ctx) is not HistoryReadContext:
                raise SnapshotUnavailable('MESSAGE context unavailable')
            principal, scope = ctx.principal, ctx.scope
            query=ctx.history_message_v5 if history else ctx.query_edit_message if edit else ctx.query_trip_message if formal else ctx.query_travel_message if travel else ctx.query_message
            record=query(message_id)
            if record is None:
                raise SnapshotUnavailable('original message unavailable')
            original=record.stored if travel or history else record
            r = original.receipt
            binding = Binding(scope, r.conversation_id, r.generation, r.message_id, r.run_id, r.sequence)
            repository = self.resolve_run_repository(principal, scope)

            def source_guard():
                if (ctx.principal != principal or ctx.scope != scope or repository.scope != scope
                        or query(message_id) != record):
                    raise SnapshotChanged('original source changed')

            source_guard()  # Resolver callbacks cannot replace the original source.
            first = _checked_recovery(repository, binding)
            if first.state.scoped_result is not None and not results and not history:
                raise SnapshotUnavailable('scoped result requires appended read version')
            encoded = encode(first.state,original,record) if history else encode(first.state,original,record.reference) if travel else encode(first.state, original)
            if type(encoded) is not bytes:
                if inspect.iscoroutine(encoded):
                    encoded.close()
                raise SnapshotUnavailable('projection must return materialized bytes')
            if len(encoded) > configuration.max_response_bytes:
                raise SnapshotTooLarge('projected envelope exceeds configured bound')
            # Projection, encoding and final envelope bound precede every final guard.
            final = _checked_recovery(repository, binding)
            if final.state != first.state or final.cursor != first.cursor:
                if (final.cursor.epoch == first.cursor.epoch
                        and final.cursor.after == first.cursor.after
                        and final.state.usage == first.state.usage
                        and final.state.sequence > first.state.sequence
                        and final.state.events[:first.state.sequence] == first.state.events):
                    source_guard()
                    raise RunSnapshotAdvanced('RUN changed during snapshot projection')
                raise SnapshotChanged('RUN changed during snapshot projection')
            source_guard()
            return encoded

        # MESSAGE rejects deferred/cross-thread contexts and rechecks the same
        # principal/scope after the callback. Any exception/cancellation withholds bytes.
        return self.message_boundary.with_history_context(token, operation)
