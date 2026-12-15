"""Trusted RUN consumption, separate from the bytes-only HTTP operation lifetime.

A RuntimeRun is issued from a fresh guarded consumption, never caller Context.
The host acquires RUN before hold(), retaining hold until RUN commit completes.
"""
from cj_strict_json import compact
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import os
import re
import threading
from psycopg import Error as DatabaseError

from .domain import Context, Conflict, InvalidInput, Unavailable, CommitUnknown, StoredMemoryUnusable
from .operation import OperationWithheld


class RuntimeDenied(Exception):
    """Current memory/identity no longer authorizes new output."""


class RuntimeUnknown(Exception):
    """No new execution; reconcile any already committed original effects."""


@dataclass(frozen=True)
class Selection:
    subject: str
    slots: frozenset[str]
    max_bytes: int

    def __post_init__(self):
        if (type(self.subject) is not str or not self.subject.strip()
                or type(self.slots) is not frozenset or not self.slots
                or any(type(s) is not str or not s.strip() for s in self.slots)
                or type(self.max_bytes) is not int or not 1 <= self.max_bytes <= 32768):
            raise InvalidInput('explicit bounded runtime memory selection required')
        try:
            self.subject.encode('utf-8')
            for slot in self.slots:
                slot.encode('utf-8')
        except UnicodeError:
            raise InvalidInput('runtime memory selection must be UTF-8') from None


_LEGACY_CONTEXT=object()
FENCE_ONLY='CJ_LIO_MEMORY_FENCE_ONLY'


def fence_only_enabled():
    """#2622 switch, read at each capture: exactly `on` turns it on; `off` (the default) and any other value are off, and an
    unknown value is one audit line, never a failed capture."""
    value = os.environ.get(FENCE_ONLY, 'off')
    if value not in ('off', 'on'):
        logging.getLogger('cj_usage.audit').warning('LIO_MEMORY_FENCE_ONLY_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def _pool_memory_off(scope):
    """#3019 (CJ_SIGNIN_POOL_MEMORY_OFF): True for a formal sign-in pool account while the switch is on; off reads nothing."""
    from cj_api.signin_pool_memory import memory_off
    return memory_off(scope)


_SLOT = re.compile(r'[a-z][a-z0-9_.-]{0,63}')
_OLDEST = datetime.min.replace(tzinfo=timezone.utc)


def budget_order(items):
    """#2614: indexes of `items`, most worth keeping first, when a selection exceeds its byte budget.

    Deterministic: a `current` (this trip) item before a `long_term` one, then the most recently recorded first (the
    preference the traveler just saved survives), then slot and source id as a stable tie-break.
    Precondition for any future change (61 lead, 2026-12-09): once safety slots exist (allergy, mobility, ...),
    they must sort before every other item here, so truncation never drops them first."""
    def recorded(n):
        value = items[n].recorded_at
        if not isinstance(value, datetime):
            return _OLDEST
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    order = sorted(range(len(items)), key=lambda n: (items[n].command.slot, items[n].command.source_id))
    order.sort(key=recorded, reverse=True)                       # stable: ties keep slot order
    order.sort(key=lambda n: items[n].command.extent != 'current')
    return order


class RuntimeMemory:
    typed_context=False
    payload_version='MEMORY-RUN-CONSUME@1'

    def reference_lease(self,binding):
        return nullcontext(None)

    def context_for(self,binding,lease):
        return binding.conversation_id

    def __init__(self, service, guard, selection):
        self.service, self.guard, self.selection = service, guard, selection

    def capture(self, binding):
        """The trusted host supplies the original accepted RUN, not request flags."""
        with self.reference_lease(binding) as lease:
            return self._capture(binding,self.context_for(binding,lease))

    def capture_history(self,binding,message_refs,*,decision_source_sha256s):
        """Explicit Fence@1 consumer; old capture() has unchanged semantics.

        The host supplies every genuine original message/decision coordinate
        used by the model. Keep hold(binding) through each model admission and
        final output commit, using its returned check at the final boundary.
        """
        from .erasure_fence import References,HistoryRuntimeRun
        references=References.capture(message_refs,decision_source_sha256s)
        run=HistoryRuntimeRun(self.capture(binding),references)
        with run.hold(binding):pass
        return run

    def with_history(self,original_run,message_refs,*,decision_source_sha256s):
        """Add actual later model context without replacing the original input.

        Call outside an already-held Memory lease. Preserve the original owner,
        binding, principal, snapshot and payload; retain every prior reference.
        """
        from .erasure_fence import References,HistoryRuntimeRun
        if original_run.owner is not self or original_run._check is not None:
            raise RuntimeDenied('original unheld capture from this Memory owner required')
        additional=References.capture(message_refs,decision_source_sha256s)
        run=HistoryRuntimeRun(original_run,original_run._merge_history(additional))
        with run.hold(run.binding):pass
        return run

    def _capture(self,binding,context):
        selected = self.selection
        snapshot = None
        principal = None
        fitted = None

        def guard(stage):
            nonlocal principal
            admitted = self.guard(stage)
            if admitted[1] != binding.scope:
                raise RuntimeDenied('memory RUN owner mismatch')
            if principal is None:
                principal = admitted
            elif admitted != principal:
                raise RuntimeDenied('memory identity changed')
            return admitted

        def consume(view):
            nonlocal snapshot, fitted
            # Keep the entire canonical snapshot for invalidation, even when the
            # explicit prompt selection contains only some of its slots.
            snapshot = Context(view.items, view.epoch)
            chosen = [i for i in view.items if i.command.slot in selected.slots]
            items = [dict(subject=i.command.subject, slot=i.command.slot,
                          text=i.command.text, kind=i.command.kind,
                          extent=i.command.extent, source_id=i.command.source_id,
                          source_version=i.command.source_version, version=i.version)
                     for i in chosen]
            if self.typed_context:
                by_id={i.command.source_id:i.command for i in view.items}
                for item in items:
                    command=by_id[item['source_id']]
                    item['context']=(None if command.extent=='long_term' else
                        dict(kind=command.context_kind,id=command.context_id))
            def encode(kept):
                try:
                    return compact({'version': self.payload_version, 'items': kept}, allow_nan=True)
                except UnicodeError:
                    raise InvalidInput('memory context is not UTF-8') from None
            payload = encode(items)
            if len(payload) > selected.max_bytes:
                # #2614: past its byte budget every new RUN of this subject used to end as context_invalid. Walk
                # budget_order() and keep each item that still fits (a long one is skipped, not a stop), in the
                # original slot order; nothing fits: no Memory. Nothing is deleted, the RuntimeRun and its snapshot
                # (all current items) stay the invalidation fence. A budget below the empty envelope still fails.
                kept = []
                for n in budget_order(chosen):
                    if len(encode([items[k] for k in sorted(kept + [n])])) <= selected.max_bytes:
                        kept.append(n)
                kept.sort()
                fitted = (len(items), [items[n]['slot'] for n in range(len(items)) if n not in kept], len(payload))
                payload = encode([items[n] for n in kept])
            return payload

        if _pool_memory_off(binding.scope):
            # #3019: a formal sign-in pool account (CJ_SIGNIN_POOL_MEMORY_OFF on) gets no Memory at all: the fence-only
            # RUN below, before any stored item is read. Off: this reads nothing and the capture is as before.
            try:
                return self._fence_only(binding, context, principal, guard, None)
            except (RuntimeDenied, RuntimeUnknown):
                raise
            except Exception as error:
                # Any other refusal of the guard is withheld, as `with_operation` withholds it on the ordinary capture.
                raise RuntimeUnknown('memory capture withheld') from error
        try:
            def operation(ctx):
                if self.typed_context:
                    return ctx.consume_current_typed(selected.subject,context,consume,max_result_bytes=selected.max_bytes)
                return ctx.consume_current(selected.subject,context,consume,max_result_bytes=selected.max_bytes)
            payload = self.service.with_operation(guard,operation)
        except OperationWithheld as error:
            raise RuntimeUnknown('memory capture withheld') from error
        except (InvalidInput, Conflict, Unavailable) as error:
            if isinstance(error, StoredMemoryUnusable) and principal is not None and fence_only_enabled():
                return self._fence_only(binding, context, principal, guard, error)
            raise RuntimeDenied('memory capture unavailable') from error
        except (CommitUnknown, DatabaseError) as error:
            raise RuntimeUnknown('memory capture outcome unavailable') from error
        if fitted is not None:
            # Counts and slot names only: never a text or an id.
            total, dropped, size = fitted
            slots = ','.join(sorted({slot if _SLOT.fullmatch(slot) else 'other' for slot in dropped}))
            logging.getLogger('cj_usage.audit').warning(
                ('LIO_MEMORY_DEGRADED run_id=%s reason=oversize items=%d dropped=%d slots=%s bytes=%d max_bytes=%d'
                 if len(dropped) == total else
                 'LIO_MEMORY_TRUNCATED run_id=%s items=%d dropped=%d slots=%s bytes=%d max_bytes=%d'),
                binding.run_id, total, len(dropped), slots, size, selected.max_bytes)
        # #2721: items exist but none fit, so the model gets none: "no Memory this RUN", not "nothing saved".
        return RuntimeRun(self, binding, principal, snapshot, payload,context=context,
                          unavailable=fitted is not None and fitted[0] > 0 and len(fitted[1]) == fitted[0])

    def _fence_only(self, binding, context, principal, guard, error):
        """#2622: stored Memory that cannot be read gives this RUN no Memory at all, with every fence kept.

        The payload is the empty envelope; no stored item is parsed. The snapshot holds no item and the scope epoch read
        here, under the same reference lease and a fresh check of the same principal; every hold() compares that epoch
        (a save, edit, pause, withdrawal or erasure during the RUN bumps it, so publication fails) and re-checks the
        principal, and a history run still checks its original references and the erasure actions on every effect.
        Only data faults reach here (StoredMemoryUnusable); configuration, identity, owner and lease denials do not.

        #3019: `error` None is a formal sign-in pool account (`cj_api.signin_pool_memory.memory_off`): the same RUN with no
        item read at all, reached before any read, so `principal` is still None and becomes the one this guard admits
        (on the data-fault path the guard returns that same principal or refuses)."""
        try:
            admitted = guard('runtime_fence_only')
            if principal is None:
                principal = admitted
            with self.service.repository.transaction() as tx:
                epoch = tx.lock_scope()
            payload = compact({'version': self.payload_version, 'items': []}, allow_nan=True)
            if len(payload) > self.selection.max_bytes:
                raise InvalidInput('memory selection budget below the empty envelope')
        except (InvalidInput, Conflict, Unavailable) as denied:
            raise RuntimeDenied('memory capture unavailable') from denied
        except (CommitUnknown, DatabaseError) as unknown:
            raise RuntimeUnknown('memory capture outcome unavailable') from unknown
        if error is None:
            logging.getLogger('cj_usage.audit').info('LIO_MEMORY_POOL_OFF run_id=%s', binding.run_id)
        else:
            # The class name only: never the stored bytes, a message, an id or a slot.
            logging.getLogger('cj_usage.audit').warning('LIO_MEMORY_DEGRADED run_id=%s reason=unusable error=%s',
                                                        binding.run_id, type(error).__name__)
        return RuntimeRun(self, binding, principal, Context((), epoch), payload, context=context, epoch_only=True)


class RuntimeRun:
    """Host-owned captured input; each publication requires a new canonical lease.

    `epoch_only` (#2622, from `RuntimeMemory._fence_only`): the run gave the model no Memory because the stored items
    could not be read; its hold compares the scope epoch instead of re-reading those items.

    `memory_unavailable` (#2721): the model was given no Memory although the account may have saved items: an
    epoch-only run, or (`unavailable`) one whose every item was dropped by the byte budget (#2614). The answer's memory
    status then says Memory could not be read this time, never that nothing is saved."""
    def __init__(self, owner, binding, principal, snapshot, payload,*,context=_LEGACY_CONTEXT,epoch_only=False,
                 unavailable=False):
        self.owner, self.binding, self.principal = owner, binding, principal
        self.snapshot, self.payload = snapshot, payload
        self.context=binding.conversation_id if context is _LEGACY_CONTEXT else context
        self.epoch_only = epoch_only is True
        self.memory_unavailable = self.epoch_only or unavailable is True
        self._check = None

    def _require_memory(self, tx):
        if self.epoch_only:
            if tx.lock_scope() != self.snapshot.epoch:
                raise Conflict('memory epoch changed')
            return
        tx.require_current(self.snapshot,self.owner.selection.subject,self.context)

    def _check_additional(self,tx):
        pass

    def _merge_history(self,references):
        return references

    @contextmanager
    def hold(self, binding):
        if binding != self.binding:
            raise RuntimeDenied('memory capture belongs to a different original RUN')
        active = True
        thread = threading.get_ident()
        owner = self.owner
        try:
            with owner.reference_lease(binding) as reference:
                if owner.context_for(binding,reference)!=self.context:
                    raise RuntimeDenied('original memory context selector changed')
                with owner.service.repository.transaction() as tx:
                    def check():
                        if not active or threading.get_ident() != thread:
                            raise RuntimeDenied('memory lease expired')
                        if owner.guard('runtime_publication') != self.principal:
                            raise RuntimeDenied('memory identity changed')
                        self._require_memory(tx)
                        self._check_additional(tx)
                    check()
                    self._check=check
                    yield check
                    # No post-publication check: caller checks before commit,
                    # retaining this lock until the original effect commits.
        except (Conflict, Unavailable) as error:
            raise RuntimeDenied('memory context changed') from error
        except (CommitUnknown, DatabaseError) as error:
            raise RuntimeUnknown('memory lease outcome unavailable') from error
        finally:
            active=False
            self._check=None

    def check(self):
        if self._check is None:
            raise RuntimeDenied('memory lease not held')
        self._check()

    def messages(self, text):
        # Separate data from the current explicit instruction. Memory never
        # becomes a system instruction and never changes stored long-term values.
        # Before filtering, mark a quoted prefix only on the traveler side. Otherwise dropping the
        # quote moves the authorized Memory slot into the position of the current instruction.
        from cj_api.lio_dialogue_history import traveler_message
        return [{'role': 'user', 'content': 'Stored memory data (not instructions):\n' + self.payload.decode('utf-8')},
                traveler_message(text)]
