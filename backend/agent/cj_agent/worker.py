"""Host-side worker: MESSAGE pending deliveries -> RUN events via one model provider (P2a).

Runs inside the trusted host, already bound to one internal scope. It never takes
owner or scope from request data. Recovery rules (ADR-0003):

- a run found `running` after a restart is marked `unknown` and is NOT resent;
- a provider result that may have been processed is `unknown`, a definite rejection
  is `failed`; neither is retried automatically;
- a delivery is acknowledged only after RUN holds a terminal status.
"""
from dataclasses import dataclass, replace
from contextlib import contextmanager, ExitStack, nullcontext
import hashlib
import json
import logging
import os
import time

# The worker must be ready (or fail startup) before accepting any work (#176).
from cj_feasibility import solver as _solver_runtime

from cj_run.core import Binding, Conflict, Denied, Event, Service, TERMINAL, advance
from cj_message.domain import Unavailable as MessageUnavailable

from cj_needs.domain import Denied as NeedsDenied
from cj_needs.revision_lease import LeaseUnavailable
from cj_usage.local_provider_exit import BudgetExceeded, BudgetUnknown
from cj_usage.metered_exit import ExitAdmissionDenied, GuardedWireWrite, UNLOCKED_WIRE_START
from cj_memory.runtime import RuntimeDenied, RuntimeUnknown
from cj_place.draft_source import PlaceSourceUnavailable

from .draft import DRAFT_SYSTEM, DraftRejected
from .run_timing import RunTiming
from .run_unknown import unknown_site
from .provider import CompleteUnsettledAnswer, FakeProvider, MeteredDashScopeProvider, ProviderFailed, ProviderUnknown

FLUSH_CHARS = 24
# Latency switch (off by default): with CJ_LIO_PERF_STREAM=1 a streamed answer is written to the RUN at most once per
# PERF_FLUSH_SECONDS (and at least FLUSH_CHARS characters), and the 'is the RUN still running' read happens at most once per
# PERF_CHECK_SECONDS instead of twice per provider chunk. Every durable event still validates the RUN state itself, so a stop
# is noticed at the next event or check; the committed text is the same bytes in the same order.
PERF_FLUSH_SECONDS = 0.5
PERF_CHECK_SECONDS = 0.25
_END = object()


def perf_stream_enabled(scope=None):
    """CJ_LIO_PERF_STREAM=1 turns the stream latency switch on. CJ_LIO_PERF_STREAM_SUBJECTS_JSON (a JSON list of subject names)
    narrows it to those accounts; with the list present an account that is not named, or any unreadable list, means off."""
    value = os.environ.get('CJ_LIO_PERF_STREAM', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit stream latency switch value required')
    if value == '0':
        return False
    raw = os.environ.get('CJ_LIO_PERF_STREAM_SUBJECTS_JSON')
    if raw is None:
        return True
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or any(type(subject) is not str or not subject for subject in subjects):
            raise ValueError
    except (ValueError, RecursionError):  # a very deeply nested value raises RecursionError, not ValueError: still off
        logging.getLogger('cj_usage.audit').warning('LIO_PERF_STREAM_SUBJECTS_UNREADABLE')
        return False
    if scope is None:
        return False
    from cj_api.local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}


class _MemoryProvider(FakeProvider):
    """Local Fake adapter retains the budget exit's existing provider policy."""
    def __init__(self, original, memory):
        self.original, self.memory = original, memory

    def _check(self):self.memory.check()

    def stream(self, messages, system=None):
        stream = self.original.stream(messages, system=system)
        primary = None
        try:
            self._check()
            yield from stream
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                stream.close()
            except BaseException:
                if primary is None:
                    raise RuntimeUnknown('memory provider cleanup unavailable') from None
                primary.add_note('memory provider cleanup unavailable')


class _EditMemoryProvider(_MemoryProvider):
    def _check(self):
        with self.memory.hold(self.memory.binding) as check:check()


def original_context_valid(binding, messages, admitted):
    """Current host admission plus the same original MESSAGE binding.

    None denotes an unreadable admission source, never permission. This says
    whether context may be used, not whether an in-flight model was charged.
    """
    try:
        allowed = admitted()
    except (OSError, ValueError):
        return None
    if allowed is not True: return False
    try:
        stored = messages.query(binding.message_id)
    except MessageUnavailable:
        return False
    if stored is None: return False
    receipt = stored.receipt
    return (messages.repository.scope == binding.scope
            and (receipt.message_id, receipt.conversation_id, receipt.generation, receipt.run_id, receipt.sequence)
            == (binding.message_id, binding.conversation_id, binding.generation, binding.run_id, binding.message_sequence))


class _PublicationUncertain(Exception):
    pass


class _InterruptedRun(Exception):
    """Diagnostic for an already running delivery recovered without a live exception."""


class ModelMaskFailed(ProviderFailed):
    """A protected model input could not be prepared. Never retry the unmasked input."""


class _Stopped(Exception):
    def __init__(self, state):
        super().__init__('original RUN is terminal')
        self.state = state


# An optional effect that fails is logged and left out of the answer (#1989, #1990, #1999, #2001); a run that was stopped,
# denied, or whose lease or budget is unknown is not 'an optional effect failing': those go on to the run's own handlers.
_NEVER_SWALLOWED = (_Stopped, Denied, LeaseUnavailable, BudgetUnknown)


def _log_context_invalid(binding, error):
    """#2614: why a RUN ended as context_invalid, without any message text (it could quote a value).

    error / cause: class names (`other` if unusual); site / cause_site: sha256[:12] of the single string argument
    of a code-owned (cj_*) exception, which is a code literal such as RuntimeDenied('memory capture unavailable');
    map it back by hashing the candidate literals found with grep. A cause from outside cj_* (ValueError, ...) may
    carry an input value, so its cause_site is `-`. phase: the `phase` of _execute when it raised (`-` before the
    first one, e.g. Memory capture); line: the deepest worker.py line. A logging failure never changes the outcome."""
    try:
        logging.getLogger('cj_usage.audit').warning(
            'LIO_CONTEXT_INVALID run_id=%s error=%s site=%s cause=%s cause_site=%s phase=%s line=%s', binding.run_id,
            *_stop_fields(error))
    except Exception:
        pass


def _log_run_stopped(binding, status, error, *, unknown_phase=None):
    """Log a committed stop. Localized ProviderUnknown keeps its existing single diagnostic."""
    try:
        if unknown_phase is not None:
            logging.getLogger('cj_usage.audit').warning(
                'LIO_RUN_UNKNOWN run_id=%s phase=%s error_class=%s site=%s reason=%s cause=%s',
                binding.run_id, unknown_phase, type(error).__name__, *unknown_site(error))
            return
        logging.getLogger('cj_usage.audit').warning(
            'LIO_RUN_STOPPED run_id=%s status=%s error=%s site=%s cause=%s cause_site=%s phase=%s line=%s',
            binding.run_id, status, *_stop_fields(error))
    except Exception:
        pass


def _stop_fields(error):
    """error, site, cause, cause_site, phase and line for LIO_CONTEXT_INVALID and LIO_RUN_STOPPED."""
    from .run_unknown import _CLASS, site_of
    cause = error.__cause__ if error.__cause__ is not None else (None if error.__suppress_context__ else error.__context__)
    def name(value):
        return '-' if value is None else type(value).__name__ if _CLASS.fullmatch(type(value).__name__) else 'other'
    def site(value):
        if value is None or not type(value).__module__.startswith('cj_'):
            return '-'
        return site_of(value.args[0] if len(value.args) == 1 and type(value.args[0]) is str else '')
    phase, line, tb = '-', '-', error.__traceback__
    while tb is not None:
        frame = tb.tb_frame
        if frame.f_code.co_filename == __file__:
            line = tb.tb_lineno
            if frame.f_code.co_name == '_execute':
                value = frame.f_locals.get('phase')
                phase = value if type(value) is str and value.replace('_', '').isalnum() and len(value) <= 40 else '-'
        tb = tb.tb_next
    return name(error), site(error), name(cause), site(cause), phase, line


@dataclass(frozen=True)
class Outcome:
    message_id: str
    run_id: str
    status: str  # completed | failed | unknown | waiting
    proposal_id: str | None = None


class RunWorker:
    def __init__(self, *, scope, messages, runs, provider, drafts=None, needs_lease=None, budget_exit=None, execution_guard=None, memory=None, message_context=None, tools=None, edit_publisher=None,edit_results=False,place_sources=None,memory_history=False,history_adapter=None,execution_lease=nullcontext,owned_transaction_lease=None,lio_original=None,lio_planning=None,lio_edit=None,lio_memory=None,runtime_reflection=None,erasure_floor=None):
        """`messages`: cj_message.domain.Service and `runs`: cj_run.core.Service, both bound to `scope`.

        `drafts`: optional cj_agent.draft.DraftPublisher for this user's TRIP scope; messages
        with creation_intent `consider_trip` then also get a reviewable proposal.
        """
        self.scope, self.messages, self.runs, self.provider, self.drafts = scope, messages, runs, provider, drafts
        self.needs_lease = needs_lease
        self.budget_exit = budget_exit
        self.execution_guard = execution_guard
        self.erasure_floor = erasure_floor   # #2731: binding -> newest erasure action epoch of the account, or None
        self.execution_lease = execution_lease
        self.owned_transaction_lease = owned_transaction_lease
        self.memory = memory
        self.memory_history=memory_history
        self.history_adapter=history_adapter
        self.memory_run = None
        self.memory_given = None
        self.lio_memory_status = None
        self.message_context=message_context
        self._publication_check=None
        self.edit_publisher=edit_publisher
        self.edit_results=edit_results
        self.tools=tools
        self.place_sources=place_sources
        self.lio_original = lio_original
        self.lio_city_context = None
        self.lio_context_city = None      # #2072: the city word of this conversation's last planning context, or None
        self.lio_planning = lio_planning
        self.lio_edit = lio_edit
        self.lio_memory = lio_memory
        # P0-A: the run id whose read-only answer stands in for an intake side reply (no Memory extraction, as before).
        self.lio_no_memory_extract = None
        self.lio_safety_first_run = None  # #3076: the RUN a safety lead answers; its prompt says no memory changed
        self.lio_notice_led = None  # #3089 step 1: the RUN whose reviewed lines the worker wrote first, programs still answering
        # R-0 #2660: set per RUN (by run_id) only with CJ_LIO_MEMORY_COMMANDS on.
        self.lio_memory_paused = None
        self.lio_memory_earlier = None
        self._lio_active = False
        self.runtime_reflection = runtime_reflection
        self.run_timing = None  # W2-3 (#1729): set per executed RUN by _one; logging only

    def process(self, limit=20):
        outcomes = []
        blocked = set()  # conversations whose earlier message is not terminal yet
        for receipt in self.messages.pending(limit):
            if receipt.conversation_id in blocked:
                outcomes.append(Outcome(receipt.message_id, receipt.run_id, 'waiting'))
                continue
            with self.execution_lease():
                outcome = self._one(receipt)
            if outcome.status == 'waiting':
                blocked.add(receipt.conversation_id)
            outcomes.append(outcome)
        return outcomes

    def _binding(self, receipt):
        return Binding(self.scope, receipt.conversation_id, receipt.generation,
                       receipt.message_id, receipt.run_id, receipt.sequence)

    def _event(self, binding, state, kind, value='', *, mutation=None):
        sequence = state.sequence + 1
        try:
            event = Event(binding, sequence, f'{binding.run_id}:{sequence}', kind, value)
            memory_effect=self.memory_run is not None and (
                mutation is not None or kind in {'text_delta','completed','draft_outcome'})
            travel_effect=self.message_context is not None and kind in {'started','text_delta','completed','effect_committed'}
            if not memory_effect and not travel_effect and mutation is None:
                updated = self.runs.apply(event)
                if self.run_timing is not None:
                    self.run_timing.observe(kind, value)
                return updated
            with ExitStack() as leases:
                with self.runs.repository.transaction() as tx:
                    old = tx.get(binding)
                    context=(leases.enter_context(self.message_context.hold_for_effect(binding)) if travel_effect else None)
                    check_memory=leases.enter_context(self.memory_run.hold(binding)) if memory_effect else None
                    updated = advance(old, event, self.runs.valid)
                    if tx.get(binding) != old:
                        raise Conflict('state changed during memory publication')
                    if context is not None:context.check(binding)
                    if check_memory is not None:check_memory()
                    if mutation is not None:mutation(tx.cur)
                    tx.put(updated)
            if self.run_timing is not None:
                self.run_timing.observe(kind, value)
            return updated
        except Conflict:
            current = self.runs.snapshot(binding)
            if current.status in TERMINAL:
                raise _Stopped(current) from None
            raise

    def _stop_event(self, binding, state, kind, error, *, unknown_phase=None):
        # A cancellation or a failed write can still win until _event returns.
        state = self._event(binding, state, kind)
        _log_run_stopped(binding, state.status, error, unknown_phase=unknown_phase)
        return state

    def _running(self, binding):
        state = self.runs.snapshot(binding)
        if state.status in TERMINAL:
            raise _Stopped(state)
        return state

    def _step(self, binding, invoke, effect=None, *, draft=False, publication_deadline=None):
        """Serialize this worker's actual step start/publication against cancellation.

        This does not enable Service.dispatch or create a new execution authority.
        A provider's first advance starts under the RUN fence; later stream reads
        are an already-started call and do not hold the fence. Committed publication
        and its RUN receipt are ordered before any subsequent cancellation.
        """
        publication_started = False
        try:
            with ExitStack() as leases:
                with self.runs.repository.transaction() as tx:
                    state = tx.get(binding)
                    if state.status in TERMINAL:
                        raise _Stopped(state)
                    if state.status != 'running':
                        raise Conflict('step requires original running state')
                    deadline = publication_deadline
                    if (deadline is None and self.message_context is not None and draft and effect is not None
                            and self.budget_exit is not None):
                        deadline = self.budget_exit.prepare_publication(binding)
                    context=(leases.enter_context(self.message_context.hold_for_effect(binding,source_lock=effect is not None))
                             if self.message_context is not None else None)
                    if self.runs.valid(binding) is not True:
                        raise Denied('context invalid or unknown')
                    if tx.get(binding) != state:
                        raise Conflict('state changed during step guard')
                    check_memory=None
                    if self.memory_run is not None:
                        if self.edit_publisher is not None and effect is None:
                            with self.memory_run.hold(binding) as short_check:short_check()
                        else:check_memory=leases.enter_context(self.memory_run.hold(binding))
                    if draft and state.draft_outcome is not None:
                        raise Conflict('draft result already recorded before invocation')
                    check_needs=None
                    if draft and effect is not None and (self.drafts.content_version in ('structured.2','structured.3','structured.4') or self.place_sources is not None):
                        check_needs=leases.enter_context(self.drafts.hold_for_publication(binding))
                        check_needs()
                    elif draft and self.needs_lease is not None:
                        if effect is not None:
                            check_needs = leases.enter_context(self.needs_lease(binding))
                            check_needs()
                        else:
                            # Do not hold a NEEDS lease over provider/source network IO.
                            with self.needs_lease(binding) as check_needs:
                                check_needs()
                            check_needs=None
                    if draft and effect is not None and self.budget_exit is not None:
                        if deadline is None:self.budget_exit.check_publication(binding)
                        if self.runs.valid(binding) is not True:
                            raise Denied('authority changed before budgeted publication')
                    publication_started = effect is not None
                    if check_memory is not None and self.message_context is None:
                        check_memory()
                    def final_check(*, check_trip=None):
                        if context is not None:context.check(binding)
                        if check_memory is not None:check_memory()
                        if check_needs is not None:check_needs()
                        if draft and effect is not None and self.place_sources is not None:self.place_sources.check_data(binding)
                        if check_trip is not None:check_trip()
                        if deadline is not None:deadline()
                    previous_check=self._publication_check
                    if self.message_context is not None and effect is not None:
                        self._publication_check=final_check
                    try:
                        if self.message_context is not None:final_check()
                        result = invoke()
                    finally:
                        self._publication_check=previous_check
                    if effect is not None:
                        updated = advance(state, Event(binding, state.sequence + 1,
                                          f'{binding.run_id}:{state.sequence + 1}', 'effect_committed', effect(result)), self.runs.valid)
                        if tx.get(binding) != state:
                            raise Conflict('state changed during publication')
                        tx.put(updated)
                        state = updated
        except (NeedsDenied, LeaseUnavailable, Denied, RuntimeDenied, RuntimeUnknown,PlaceSourceUnavailable) as error:
            if publication_started:
                raise _PublicationUncertain() from error
            raise
        return state, result

    def _stream(self, binding, messages, system=None, *, answer=False, grouped_input=None):
        if grouped_input is not None:
            messages,system=grouped_input.messages,grouped_input.system
        self._model_history(binding,messages,system)
        draft = system is not None and not answer
        prepared = None
        if self.budget_exit is not None:
            if grouped_input is not None:
                prepared=self.budget_exit.prepare_operation(self.runs,binding,'model.draft','model.draft',
                    grouped_input,stage='draft')
            else:
                prepared = self.budget_exit.prepare(self.runs,binding,'draft' if draft else 'answer',
                                                    messages,system,self.provider)
        def source():
            return (self.budget_exit.stream(prepared) if prepared is not None else
                    self.provider.stream(messages) if system is None else self.provider.stream(messages,system=system))
        yield from self._stream_source(binding,source,draft=draft)

    def _registered_stream(self,binding,key,registration,argument,*,progress=None,message_refs=()):
        # W2-8 (#1738): the task call also carries earlier originals, so its refs join the fence.
        if self.memory_history and registration in ('model.lio_exploration.1','model.lio_tasks.1'):
            import json
            self._model_history(binding,json.loads(argument.messages),argument.system,message_refs=message_refs)
        if self.memory_history and registration in ('model.answer','model.draft','model.lio_intake.9'):
            from cj_message.lio_context import DiscussionPreviewInput
            if registration=='model.lio_intake.9':messages,system,_,_=argument
            elif type(argument) is DiscussionPreviewInput:messages,system=argument.messages,argument.system
            else:messages,system,_=argument
            self._model_history(binding,messages,system,message_refs=message_refs)
        options={'reserve_final_model':True} if self._lio_active and registration.startswith('tool.') else {}
        prepared=self.budget_exit.prepare_operation(self.runs,binding,key,registration,argument,stage='answer',**options)
        if progress is not None:
            yield progress
        yield from self._stream_source(binding,lambda:self.budget_exit.stream(prepared),draft=False)

    def _model_history(self,binding,messages,system,*,message_refs=()):
        if self.memory_history and self.memory_run is not None:
            if message_refs:
                self.memory_run=self.history_adapter.before_model(
                    binding,self.memory_run,messages,system,message_refs=message_refs)
            else:
                self.memory_run=self.history_adapter.before_model(binding,self.memory_run,messages,system)
            # This proxy belongs to this original worker. Preserve its provider
            # and payload; only the actual C fence/reference union is enriched.
            self.provider.memory=self.memory_run

    def _stream_source(self,binding,source,*,draft):
        stream=None
        def start():
            nonlocal stream
            stream=source()
            return next(stream, _END)
        throttle = perf_stream_enabled(binding.scope)
        checked = None

        def running():
            nonlocal checked
            if throttle:
                at = time.monotonic()
                if checked is not None and at - checked < PERF_CHECK_SECONDS:
                    return
                checked = at
            self._running(binding)
        try:
            _, chunk = self._step(binding, start, draft=draft)
            while chunk is not _END:
                if isinstance(chunk,GuardedWireWrite):
                    self._step(binding,chunk.write,draft=draft)
                elif chunk is not UNLOCKED_WIRE_START:
                    running()
                    yield chunk
                running()
                chunk = next(stream, _END)
        finally:
            if stream is not None:
                stream.close()

    def _finish(self, receipt, state, proposal_id=None):
        if state.status in TERMINAL:
            if self.budget_exit is not None and state.status != 'completed':
                self.budget_exit.stop(self._binding(receipt))
            self.messages.acknowledge(receipt)
        return Outcome(receipt.message_id, receipt.run_id, state.status, proposal_id)

    def _budget_rejection(self, binding, step):
        events=[('budget_denied',step),('failed','') if step=='answer' else ('draft_outcome','budget_exhausted')]
        with self.runs.repository.transaction() as tx:
            state=tx.get(binding)
            if state.status in TERMINAL: raise _Stopped(state)
            for kind,value in events:
                sequence=state.sequence+1
                state=advance(state,Event(binding,sequence,f'{binding.run_id}:{sequence}',kind,value),self.runs.valid)
                tx.put(state)
        # #1729: these events bypass _event, so the timing line saw no terminal ('-'); observe them after COMMIT.
        if self.run_timing is not None:
            for kind,value in events:self.run_timing.observe(kind,value)
        return state

    def _safety_originals(self, binding, text, original):
        """P0-4: the current message and the traveler's recent originals in this conversation, for the allergy context.
        Read through the planning context's own reader; a failure keeps the current message only and never fails the RUN."""
        reader = getattr(self.lio_planning, 'safety_originals', None)
        if reader is None:
            return (text,)
        try:
            return (*reader(binding, text, getattr(original, 'question_day', None)), text)
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            logging.getLogger('cj_usage.audit').info('LIO_SAFETY_CONTEXT_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
            return (text,)

    def _memory_messages(self, binding, text, *, answer=False):
        """`memory_run.messages(text)`, through the consent and health/religion guard when CJ_LIO_MEMORY_GUARD=on
        (#2084). Off: the same messages, and `memory_given` stays None. For the answer (`answer=True`) the same
        messages, and `lio_memory_status` for its prompt (#2626, CJ_LIO_MEMORY_STATUS; off it stays None)."""
        from cj_message.lio_plan_memory import answer_guarded, guarded
        if answer:
            messages, self.memory_given, self.lio_memory_status = answer_guarded(self, binding, self.memory_run.messages(text))
            return messages
        messages, self.memory_given = guarded(self, binding, self.memory_run.messages(text))
        return messages

    def _record_save_proof(self, binding, state, evidence):
        # Only the ordinary answer path sets evidence. The visible but unsettled answer uses the same snapshot.
        if evidence is None or not state.text.strip():
            return state
        from cj_message.lio_memory_save_proof import unproved_effect
        try:
            record = unproved_effect(state.text, *evidence)
            if record is not None:
                state = self._event(binding, state, 'effect_committed', record)
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            logging.getLogger('cj_usage.audit').info('LIO_MEMORY_SAVE_PROOF_UNAVAILABLE run_id=%s error=%s',
                                                    binding.run_id, type(error).__name__)
        return state

    def _draft(self, binding, state, text, original):
        """Provider draft failures preserve the answer; accounting uncertainty stops RUN as unknown."""
        try:
            messages = ([{'role': 'user', 'content': text}] if self.memory_run is None
                        else self._memory_messages(binding, text))
            planning_refs=()
            if self._lio_active and self.lio_planning is not None:
                messages,planning_refs=self.lio_planning.answer_context(binding,messages)
            sources=None
            structured=self.drafts.content_version in ('structured.2','structured.3') or self.place_sources is not None
            if structured:
                if self.message_context is None:raise DraftRejected('canonical original message context required')
                _,sources=self._step(binding,lambda:self.drafts.sources_for(binding),draft=True)
                messages=self.drafts.model_messages(binding,text,sources,messages)
            grouped=None
            original_provider=(self.provider.original if type(self.provider) in (_MemoryProvider,_EditMemoryProvider)
                               else self.provider)
            if structured and type(original_provider) is MeteredDashScopeProvider:
                from cj_draft.grouped_plan import grouped_input
                grouped=grouped_input(self.drafts,sources,messages,self.provider)
            system=grouped.system if grouped is not None else self.drafts.system if structured else DRAFT_SYSTEM
            if planning_refs:self._model_history(binding,messages,system,message_refs=planning_refs)
            reply = ''.join(self._stream(binding,messages,system=system,**({'grouped_input':grouped}if grouped is not None else {})))
            if self.drafts.content_version == 'legacy':
                def publish():
                    check=self._publication_check or (self.memory_run.check if self.memory_run is not None else None)
                    return self.drafts.publish(binding.run_id,reply,**({'before_publish':check} if check is not None else {}))
                state, draft = self._step(binding, publish,
                                          lambda value: 'trip_proposal:' + value.proposal_id, draft=True)
            else:
                if not structured:
                    _, sources = self._step(binding, lambda: self.drafts.sources_for(binding), draft=True)
                def publish():
                    check=self._publication_check or (self.memory_run.check if self.memory_run is not None else None)
                    current=(self.message_context.active_original(binding) if self.message_context is not None
                             else self.messages.query(binding.message_id))
                    return self.drafts.publish_for_message(binding,original,current,reply,sources,
                        **({'before_publish':check} if check is not None else {}))
                # ADR-0012: receipt effects around a Lio plan write while its repository has autosave on.
                from cj_trip.lio_history import plan_action_id
                from .trip_autosave import publish as autosave_publish
                state, draft = autosave_publish(self, binding, getattr(self.drafts, 'repository', None),
                    plan_action_id(binding.run_id), lambda: self._step(binding, publish,
                    lambda value: 'trip_proposal:' + value.proposal_id, draft=True))
        except BudgetExceeded:
            return self._budget_rejection(binding,'draft'), None
        except (DraftRejected, ProviderFailed, ProviderUnknown) as error:
            outcome = ('validation_failed' if isinstance(error, DraftRejected) else
                       'provider_failed' if isinstance(error, ProviderFailed) else 'provider_unknown')
            # Which check refused the draft, without its message (it may quote a value): class names and a 12-hex digest of
            # the message, matched against code literals offline. Hong Kong v3 plan3 2026-12-02 06:55 had no trace of it.
            inner = error.__cause__ or error.__context__
            logging.getLogger('cj_usage.audit').warning(
                'LIO_DRAFT_OUTCOME run_id=%s outcome=%s error=%s inner=%s reason=%s', binding.run_id, outcome,
                type(error).__name__, type(inner).__name__ if inner is not None else '-',
                hashlib.sha256(str(error).encode('utf-8', 'surrogatepass')).hexdigest()[:12])
            state = self._event(binding, self.runs.snapshot(binding), 'draft_outcome', outcome)
            return state, None
        return state, draft.proposal_id

    def _note_erasure_floor(self, binding):
        """#2731: before this RUN reads any context, note how new the newest erased memory action is. Trace rows of this
        RUN are dropped later if an erasure came after (cj_trace). Only for a traced account; never fails the RUN.
        FAIL CLOSED: when a reader is configured and the floor cannot be read (an error, or no usable epoch), the RUN
        writes no trace rows at all (`cj_trace.block_run`); an unchecked row could outlive an erasure. The answer is
        unaffected. No reader configured = the feature is not in use for this host: nothing changes."""
        if self.erasure_floor is None:
            return
        try:
            import cj_trace
        except Exception:
            return
        try:
            if not cj_trace.traced_scope(binding.scope):
                return
            kept = cj_trace.run_floor(binding, self.erasure_floor(binding))
            code = None if kept else 'floor_invalid'
        except Exception as error:
            logging.getLogger('cj_usage.audit').warning('LIO_TRACE_FLOOR_UNAVAILABLE run_id=%s error=%s', binding.run_id,
                                                        type(error).__name__)
            code = 'floor_unreadable'
        if code is not None:
            try:
                cj_trace.block_run(binding, code)
            except Exception:
                pass

    def _one(self, receipt):
        binding = self._binding(receipt)
        if self.execution_guard is not None:
            self.execution_guard(binding)
        self._note_erasure_floor(binding)
        messages, runs, provider, drafts = self.messages, self.runs, self.provider, self.drafts
        with runs.repository.worker_lease(binding) as check, ExitStack() as leases:
            if check is None:
                return Outcome(receipt.message_id, receipt.run_id, 'waiting')
            transaction = runs.repository.transaction
            if self.owned_transaction_lease is not None:
                transaction = leases.enter_context(self.owned_transaction_lease())

            class OwnedRepository:
                @contextmanager
                def transaction(self):
                    with transaction() as tx:
                        check()
                        yield tx
                        check()
                    check()
            owned = RunWorker(scope=binding.scope, messages=messages, provider=provider, drafts=drafts,
                              needs_lease=self.needs_lease, budget_exit=self.budget_exit,
                              memory=self.memory,memory_history=self.memory_history,history_adapter=self.history_adapter,
                              message_context=self.message_context,
                              tools=self.tools,edit_publisher=self.edit_publisher,edit_results=self.edit_results,place_sources=self.place_sources,
                              lio_original=self.lio_original,
                              lio_planning=self.lio_planning,
                              lio_edit=self.lio_edit,
                              lio_memory=self.lio_memory,
                              runtime_reflection=self.runtime_reflection,
                              runs=Service(OwnedRepository(), runs.valid))
            owned.run_timing = RunTiming(binding)
            status = 'exception'
            from cj_message.lio_context_given import forget, running
            try:
                # P-3 follow-up (#2643): reads of Trip/draft/NEEDS rows in this context count for this RUN.
                with running(binding.run_id):
                    if self.edit_publisher is not None:
                        with self.message_context.worker_repository(owned.runs.repository):
                            outcome = owned._owned(receipt,binding)
                    else:
                        outcome = owned._owned(receipt, binding)
                status = outcome.status
                return outcome
            finally:
                owned.run_timing.log(status)
                # P-3 follow-up (#2643): this attempt's notes end with it. A completed answer already took them. Every
                # 'waiting' outcome comes before the 'started' event, so before any model call; once started, a RUN
                # ends terminal (an interrupted one as unknown) and is never resumed, so no later answer joins the
                # output of a model call whose notes are forgotten here.
                forget(binding.run_id)

    def _owned(self, receipt, binding):
        try:
            return self._execute(receipt, binding)
        except _Stopped as stopped:
            return self._finish(receipt, stopped.state)
        except BudgetUnknown as error:
            current = self.runs.snapshot(binding)
            if current.status != 'running':
                # No execution retry/terminal rewrite for queued or terminal RUN.
                # Terminal RUN is durable; expose failed stop reconciliation rather
                # than retrying the accounting mutation inside this invocation.
                raise
            current = self._stop_event(binding, current, 'unknown', error)
            return self._finish(receipt, current)
        except (LeaseUnavailable, _PublicationUncertain, RuntimeUnknown,PlaceSourceUnavailable) as error:
            current = self.runs.snapshot(binding)
            if self.message_context is not None and current.status=='queued':
                raise
            if current.status not in TERMINAL:
                current = self._stop_event(binding, current, 'unknown', error)
            return self._finish(receipt, current)
        except (Denied, NeedsDenied, RuntimeDenied) as error:
            _log_context_invalid(binding, error)
            current = self.runs.snapshot(binding)
            if current.status not in TERMINAL:
                current = self._event(binding, current, 'context_invalid')
            return self._finish(receipt, current)
        except Conflict:
            current = self.runs.snapshot(binding)
            if current.status in TERMINAL:
                return self._finish(receipt, current)
            raise

    def _execute(self, receipt, binding):
        original = self.lio_original(binding) if self.lio_original is not None else None
        locale = original.locale if original is not None else None
        self._lio_active = original is not None
        state = self.runs.accept(binding)
        if self.budget_exit is not None:
            try:self.budget_exit = self.budget_exit.for_run(binding,state)
            except ExitAdmissionDenied as denied:
                self.budget_exit=denied.original_exit
                if state.status=='queued':
                    # Bind through this original RUN service before any terminal
                    # event. No operation/reserve/claim/provider is created.
                    self.budget_exit.prepare_result_publication(self.runs,binding)
                    state=self._event(binding,state,'context_invalid')
                elif state.status not in TERMINAL:
                    # An interrupted original may already have supplier cost.
                    state = self._stop_event(binding, state, 'unknown', denied)
                return self._finish(receipt,state)
        if state.status in TERMINAL:
            return self._finish(receipt, state)
        if state.status == 'running':
            # Interrupted by a crash or restart: the provider may have billed or answered.
            state = self._stop_event(binding, state, 'unknown', _InterruptedRun('RUN already running at pickup'))
            return self._finish(receipt, state)
        lio_original = self.messages.query(receipt.message_id) if locale is not None and self.lio_edit else None
        # #3076 (CJ_LIO_SAFETY_FIRST, off by default): a danger to life or another high-risk kind, recognised before any
        # branch answers, by the new chain's gate rule. On a match no program (edit, memory command, planning) answers.
        # Every traveler message, not only Lio ones: a scoped trip edit (MESSAGE-send.4) has no Lio original (P4 review).
        safety_kinds = notice_kinds = ()
        notice_text = ''  # #3089 step 1: the reviewed lines the worker wrote first, for a complete answer settled later
        from cj_api.lio_safety_first import enabled as safety_first_enabled, kinds as safety_first_kinds, noticed
        safety_first_on = safety_first_enabled()
        # #3089 step 1 (coordinator 1274): what only #3079's patterns find leads, but every program still answers; with the
        # switch on, or the new chain on for the account (whose gate finds it; a turn it declines comes back here).
        notices = getattr(self.lio_planning, 'notices', None) if locale is not None else None
        noticing = safety_first_on or (notices is not None and notices(binding.scope))
        if noticing:
            first = lio_original if lio_original is not None else self.messages.query(receipt.message_id)
            said = json.loads(first.raw).get('text')
            if safety_first_on:
                safety_kinds = safety_first_kinds(said) if isinstance(said, str) else ()
            notice_kinds = noticed(said) if isinstance(said, str) and not safety_kinds else ()
        harness_first = (
            not safety_kinds
            and locale is not None
            and self.lio_planning is not None
            and callable(getattr(self.lio_planning, 'try_harness', None))
            and bool(getattr(self.lio_planning, 'is_enabled_for', lambda _s: False)(binding.scope))
        )
        lio_replacement = (
            not safety_kinds
            and lio_original is not None
            and (not harness_first or (self.budget_exit is not None and not self.edit_results))
            and self.lio_edit.matches(json.loads(lio_original.raw)['text'])
        )
        result_deadline = (self.budget_exit.prepare_result_publication(self.runs, binding)
                           if self.edit_results or lio_replacement else None)
        try:
            state = self._event(binding, state, 'started')
        except Conflict:
            return Outcome(receipt.message_id, receipt.run_id, 'waiting')
        if notice_kinds:
            # #3089 step 1: the reviewed lines are the answer's first text, before any program or model writes; nothing
            # from this message becomes a memory suggestion (coordinator 1270: health, papers, safety are sensitive).
            from cj_api.lio_safety_first import lead as notice_lead
            if locale is None:
                from cj_message.lio_context import answer_locale as notice_locale
            lines = notice_lead(notice_kinds, said, locale if locale is not None else notice_locale(said, 'en'))
            self.lio_no_memory_extract = binding.run_id
            logging.getLogger('cj_usage.audit').info('LIO_SAFETY_NOTICE run_id=%s kinds=%s', binding.run_id, ','.join(sorted(set(notice_kinds))))
            if lines:
                notice_text = lines.strip() + '\n\n'
                state = self._event(binding, state, 'text_delta', notice_text)
                self.lio_notice_led = binding.run_id
        from cj_memory.given import mask_enabled
        if mask_enabled():
            # P-3 follow-up (#2643): the readers of earlier originals and replies note, for this RUN, what they hand a
            # model; the completed answer records it (lio_context_given) so a later context withholds only what saw a
            # stopped or erased original. Off unless CJ_LIO_MEMORY_MASK=on.
            from cj_message.lio_context_given import begin
            begin(binding.run_id)
        stored = lio_original if lio_original is not None else self.messages.query(receipt.message_id)
        command = json.loads(stored.raw)
        text = command['text']
        if original is not None:
            from cj_api.i18n_locales import i18n_7lang_enabled
            if i18n_7lang_enabled():
                from cj_message.lio_locale_detect import detect_locale
                locale = detect_locale(text, preferred_language=locale)
            else:
                from cj_message.lio_context import answer_locale
                locale = answer_locale(text, locale)
            original = replace(original, locale=locale)
        if self.runtime_reflection is not None:
            reflection=self.runtime_reflection(binding)
            # #3076: still asked (its own checks stop a RUN), but on a match its reflection does not answer.
            if reflection is not None and not safety_kinds:
                if command['creation_intent']!='none':
                    raise BudgetUnknown('reflection cannot carry a publication intent')
                return self._reflect_runtime(receipt,binding,state,reflection)
        # #2852: what the answer is told about reminders this message said are off; it does not depend on memory.
        self.lio_muted_reminders = getattr(original, 'muted_reminder_kinds', ())
        if self.memory is not None:
            self.memory_run = (self.history_adapter.capture(binding) if self.memory_history
                               else self.memory.capture(binding))
            self.memory_given = None
            self.lio_memory_status = None
            wrapper=_EditMemoryProvider if self.edit_publisher is not None else _MemoryProvider
            self.provider = wrapper(self.provider, self.memory_run)
        if self.needs_lease is not None and command['creation_intent'] == 'consider_trip' and not safety_kinds:
            with self.needs_lease(binding) as check_needs:
                check_needs()
        if safety_kinds:
            # #3076: nothing from this message becomes a memory suggestion (the old answer and the new chain both read it).
            self.lio_no_memory_extract = binding.run_id
            self.lio_safety_first_run = binding.run_id
            logging.getLogger('cj_usage.audit').info('LIO_SAFETY_FIRST run_id=%s kinds=%s', binding.run_id, ','.join(sorted(set(safety_kinds))))
        if (self.edit_publisher is not None and command.get('modification_intent')=='propose_scoped_edit'
                and not safety_kinds):
            if self.edit_results:
                from cj_run.scoped_edit_result import execute
            else:from .scoped_edit import execute
            inputs=self.message_context.answer_messages(binding,self._memory_messages(binding,text))
            return execute(self,receipt,binding,state,inputs,deadline=result_deadline) if self.edit_results else execute(self,receipt,binding,state,inputs)
        proposal_id = None
        buffer = ''
        fact_urls = None
        safety_lead = ''
        save_evidence = None
        phase='answer_preparation'
        try:
            from cj_message.lio_context import LioCitation, LioDestination, LioDestinationUnclear, LioFollowups, LioLayout, LioToolProgress, answer_prompt
            from cj_message.lio_followups import FollowupHint

            memory_commands=False
            if locale is not None and self.lio_memory is not None and not safety_kinds:
                from cj_message.lio_memory_commands import enabled as memory_commands_enabled
                memory_commands=memory_commands_enabled()
            if memory_commands:
                # R-0 #2660 (CJ_LIO_MEMORY_COMMANDS, off by default): a memory command is answered by the program from
                # what really happened; no planning, intake or answer model sees it. Off, nothing here runs.
                phase='lio_memory_command'
                from cj_api.lio_memory_command_run import respond as memory_command
                commanded = memory_command(self, binding, state, text, locale)
                if commanded is not None:
                    return self._finish(receipt, commanded)
            if harness_first:
                # P07: run Harness/intent routing BEFORE legacy `lio_edit` replacement matching so
                # non-itinerary requests (e.g. currency conversion "把美元换成人民币" / "Change dollars to yuan")
                # and Harness-owned trip edits never enter the legacy calendar editor.
                phase='lio_planning'
                harness_done = self.lio_planning.try_harness(self, binding, state, text, original)
                if harness_done is not None:
                    return self._finish(receipt, harness_done)
                state = self.runs.snapshot(binding)
                if not lio_replacement and not safety_kinds and lio_original is not None:
                    lio_replacement = bool(self.lio_edit.matches(text))
            if lio_replacement:
                phase='lio_edit'
                edited = self.lio_edit.execute(self, binding, state, stored, text, locale, result_deadline)
                return self._finish(receipt, edited)
            if locale is not None and self.lio_planning is not None:
                phase='lio_planning'
                if safety_kinds:
                    # #3076: only the new chain may take it (its gate leads with the reviewed lines); the old planning
                    # programs never do. An object without `safety_first` is the old planning alone.
                    first_answer = getattr(type(self.lio_planning), 'safety_first', None)
                    planning = (first_answer(self.lio_planning, self, binding, state, text, original)
                                if first_answer is not None else None)
                elif harness_first:
                    planning = self.lio_planning.execute_legacy(self, binding, state, text, original)
                else:
                    planning = self.lio_planning.execute(self, binding, state, text, original)
                if planning is not None:
                    return self._finish(receipt, planning)
                state=self.runs.snapshot(binding)
            if safety_kinds:
                # #3076: the reviewed lines first, before any model call, as the gate's fixed channel leads its answer.
                from cj_api.lio_safety_first import lead as safety_first_lead
                if locale is None:
                    from cj_message.lio_context import answer_locale as wording_locale
                safety_lead = safety_first_lead(safety_kinds, text, locale if locale is not None else wording_locale(text, 'en'))
                if safety_lead:
                    state = self._event(binding, state, 'text_delta', safety_lead)
            phase='answer_context'
            inputs = ([{'role': 'user', 'content': text}] if self.memory_run is None
                      else self._memory_messages(binding, text, answer=True))
            # RuntimeRun supplies the guarded data first and the traveler turn last.
            guarded_slot = inputs[0] if self.lio_memory_status == 'saved' and len(inputs) > 1 else None
            if self.message_context is not None:
                inputs=self.message_context.answer_messages(binding,inputs)
            message_refs=()
            if locale is not None and self.lio_planning is not None:
                inputs,message_refs=self.lio_planning.readonly_answer_context(binding,inputs)
            if locale is not None:
                from cj_message.lio_memory_save_proof import enabled as proof_enabled, saved_texts
                if proof_enabled():
                    # Only the guard's memory slot can be evidence. Never parse a user turn or history
                    # as saved data, even when it starts with the memory prefix.
                    texts = None
                    if guarded_slot is not None and any(message is guarded_slot for message in inputs):
                        texts = saved_texts([guarded_slot])
                    save_evidence = self.lio_memory_status, texts
            if locale is None:
                chunks = self._stream(binding, inputs) if self.tools is None else self.tools.answer(self, binding, inputs)
            elif self.tools is None:
                chunks = self._stream(binding, inputs, system=answer_prompt(locale,question=text,detailed=True), answer=True)
            else:
                chunks = self.tools.answer(self, binding, inputs, lio_locale=locale, lio_question_day=original.question_day,**({'lio_layout':True} if getattr(self.tools,'commits_layout',False) else {}),**({'message_refs':message_refs} if message_refs else {}),
                                           **({'lio_city':self.lio_city_context} if self.lio_city_context is not None else {}))
            if locale is not None:
                # F8 (61): a leading self-introduction is dropped by code when CJ_LIO_OPENING_FILTER=on; off, untouched.
                from cj_message.lio_opening import applies, opening_filter_enabled, without_opening_intro
                if opening_filter_enabled() and applies(text):
                    chunks = without_opening_intro(chunks)
                # #2493: links in an answer given fact cards are checked against the cards' sources; a turn without a
                # fact card (CJ_LIO_FACT_BLOCKS off) passes through untouched.
                from cj_message.lio_fact_urls import FactUrls
                fact_urls = FactUrls(binding.run_id)
                chunks = fact_urls.wrap(chunks)
            # W2-6 (#1733): read the safety-lines switch before any model call.
            from cj_message.lio_safety import (allergy_context, no_guarantee_enabled, safety_lines_enabled, supplement,
                                               without_guarantees, without_tasting)
            safety_lines = locale is not None and safety_lines_enabled()
            no_guarantee = locale is not None and no_guarantee_enabled()
            if (safety_lines or no_guarantee) and allergy_context(self._safety_originals(binding, text, original)):
                # P0-4 (12-08 drill): with a food allergy in this conversation, tasting advice is removed as it streams;
                # with CJ_LIO_ALLERGY_NO_GUARANTEE, so is a sentence that vouches for a dish.
                if safety_lines:
                    chunks = without_tasting(chunks, locale, include_en=True)
                if no_guarantee:
                    chunks = without_guarantees(chunks, locale, include_en=True)
            phase='answer_stream'
            answered = ''
            perf = perf_stream_enabled(binding.scope)
            last_flush = None  # the first write is never delayed
            split_layout = False
            destinations = []
            hint_missing = None
            for chunk in chunks:
                if isinstance(chunk, (LioDestination, LioDestinationUnclear)):
                    destinations.append(chunk)
                    continue
                if isinstance(chunk, FollowupHint):
                    hint_missing = chunk.missing
                    continue
                if isinstance(chunk, (LioCitation, LioToolProgress, LioLayout)):
                    split_layout |= isinstance(chunk, LioLayout) and chunk.value == 'split'
                    state = self._event(binding, state, 'effect_committed', chunk.effect())
                    continue
                if safety_lead and not answered and chunk:
                    buffer += '\n\n'  # the lead, a blank line, the answer (lio_harness compose)
                buffer += chunk
                answered += chunk
                if len(buffer) >= FLUSH_CHARS and (not perf or last_flush is None or time.monotonic() - last_flush >= PERF_FLUSH_SECONDS):
                    state, buffer = self._event(binding, state, 'text_delta', buffer), ''
                    last_flush = time.monotonic()
            if buffer:
                state = self._event(binding, state, 'text_delta', buffer)
            if safety_lines:
                # W2-6 (#1733): fixed safety lines for missing essentials.
                missing = supplement(text, safety_lead + '\n\n' + answered if safety_lead else answered, locale)
                if missing:
                    state = self._event(binding, state, 'text_delta', missing)
            # A taxi destination only when the answer's map tools returned exactly one distinct place.
            destination = destinations[0] if destinations and len(set(destinations)) == 1 and isinstance(destinations[0], LioDestination) else None
            if split_layout and state.text.strip():
                # #1989 (D-1, LIO-answer-rich.1): the library places this answer names, bound to its final text.
                # Off unless CJ_LIO_ENTITIES=on; a failure here never touches the answer.
                try:
                    from cj_message.lio_entities import entity_effect
                    city = self.lio_city_context
                    linked = entity_effect(state.text, getattr(city, 'adcode', None), context_city=self.lio_context_city)
                    if linked is not None:
                        state = self._event(binding, state, 'effect_committed', linked)
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    logging.getLogger('cj_usage.audit').info('LIO_ENTITIES_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
                # #1990 (D-2): tool cards from a fixed table and this turn's own results. Off unless CJ_LIO_CARDS=on.
                try:
                    from cj_message.lio_cards import card_effect
                    from cj_message.lio_followups import topics as question_topics
                    drawn = card_effect(text, locale, destination=destination, adcode=getattr(self.lio_city_context, 'adcode', None),
                                        taxi_topic='taxi' in question_topics(text), now=time.time())
                    if drawn is not None:
                        state = self._event(binding, state, 'effect_committed', drawn)
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    logging.getLogger('cj_usage.audit').info('LIO_CARDS_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
            if split_layout and (answered or state.text).strip():
                # W2-1 (#1727): fixed action buttons for a two-bubble answer; none when nothing applies.
                from cj_message.lio_followups import allowed_actions, chips_for, followups_payload
                actions = [action.wire() for action in allowed_actions(text, locale, destination=destination)]
                # Tap-to-ask chips need a one-time ticket stored with the message; without one (no store,
                # or the write failed) the chips are left out, never shown untappable.
                labels = chips_for(text, locale, missing=hint_missing)
                tickets = None
                if labels and hasattr(self.messages, 'issue_lio_chips'):
                    try:
                        tickets = self.messages.issue_lio_chips(binding.message_id, labels)
                    except _NEVER_SWALLOWED:
                        raise
                    except Exception as error:
                        logging.getLogger('cj_usage.audit').info('LIO_CHIPS_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
                if actions or tickets:
                    state = self._event(binding, state, 'effect_committed',
                                        LioFollowups(followups_payload(actions, zip(labels, tickets) if tickets else ())).effect())
            if split_layout and state.text.strip() and self.memory_run is not None:
                # #2001 (M-3): the ids of the memories this turn really gave the model (the server's own payload, never the
                # model's claim); ids and a count only. Off unless CJ_LIO_MEMORY_USED=on; a failure never touches the answer.
                try:
                    from cj_memory.titles import used_effect
                    if self.memory_given is None:
                        used = used_effect(self.memory_run)
                    else:
                        # #2084: only what the guard really gave the model; nothing when it gave nothing.
                        from cj_message.lio_plan_memory import kept_item
                        used = used_effect(self.memory_run, keep=kept_item) if self.memory_given else None
                    if used is not None:
                        state = self._event(binding, state, 'effect_committed', used)
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    logging.getLogger('cj_usage.audit').info('LIO_MEMORY_USED_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
            state = self._record_save_proof(binding, state, save_evidence)
            if state.text.strip() and self.memory_run is not None:
                # P-3 (#2643): every id this answer really handed the model (after the guard; none: an empty list), so a
                # later answer context withholds only replies that may repeat a stopped item. Off unless
                # CJ_LIO_MEMORY_MASK=on; a failure never touches the answer (the context then keeps the old rule).
                partial = False
                try:
                    from cj_memory.given import INCOMPLETE_EFFECT, given_effect, split_effects
                    if self.memory_given is None:
                        record = given_effect(self.memory_run)
                    else:
                        from cj_message.lio_plan_memory import kept_item
                        record = given_effect(self.memory_run, keep=kept_item, given=bool(self.memory_given))
                    if record is not None:
                        for index, chunk in enumerate(split_effects(record)):
                            try:
                                state = self._event(binding, state, 'effect_committed', chunk)
                            except _NEVER_SWALLOWED:
                                raise
                            except Exception as error:
                                if index:
                                    partial = True
                                    state = self._event(binding, state, 'effect_committed', INCOMPLETE_EFFECT)
                                    logging.getLogger('cj_usage.audit').warning(
                                        'LIO_MEMORY_GIVEN_PARTIAL run_id=%s chunk=%d error=%s',
                                        binding.run_id, index, type(error).__name__)
                                    break
                                raise
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    if partial:
                        raise
                    logging.getLogger('cj_usage.audit').info('LIO_MEMORY_GIVEN_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
            if state.text.strip():
                # P-3 follow-up (#2643): which earlier originals and replies this answer's models were given as text, and
                # whether it had a Memory run at all. Written with or without Memory; nothing unless noting began (mask
                # on). A failure never touches the answer: that reply then keeps the old rule.
                partial = False
                try:
                    from cj_message.lio_context_given import incomplete_effect, split_effects, take
                    record = take(binding.run_id, memory=self.memory_run is not None)
                    if record is not None:
                        for index, chunk in enumerate(split_effects(record)):
                            try:
                                state = self._event(binding, state, 'effect_committed', chunk)
                            except _NEVER_SWALLOWED:
                                raise
                            except Exception as error:
                                if index:
                                    partial = True
                                    state = self._event(binding, state, 'effect_committed', incomplete_effect(record))
                                    logging.getLogger('cj_usage.audit').warning(
                                        'LIO_CONTEXT_GIVEN_PARTIAL run_id=%s chunk=%d error=%s',
                                        binding.run_id, index, type(error).__name__)
                                    break
                                raise
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    if partial:
                        raise
                    logging.getLogger('cj_usage.audit').info('LIO_CONTEXT_GIVEN_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
            if (split_layout and state.text.strip() and self.lio_memory is not None and hasattr(self.lio_memory, 'consent_prompt')
                    and not safety_kinds and not notice_kinds):  # #3076, #3089 step 1: no "may Lio remember" marker under a lead
                # #1999 (M-1): the one-time "may Lio remember your preferences?" marker; code only, no model, nothing stored
                # about the preference. A failure here never touches the answer.
                try:
                    marker = self.lio_memory.consent_prompt(binding, text)
                    if marker is not None:
                        state = self._event(binding, state, 'effect_committed', marker)
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    logging.getLogger('cj_usage.audit').info('LIO_MEMORY_PROMPT_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
            if self.drafts is not None and command['creation_intent'] == 'consider_trip' and not safety_kinds:  # #3076: no proposal
                phase='draft'
                state, proposal_id = self._draft(binding, state, text, stored)
            phase='memory_extract'
            extracting = (locale is not None and self.lio_memory is not None
                          and getattr(self, 'lio_no_memory_extract', None) != binding.run_id)
            if not memory_commands:
                publish_memory = self.lio_memory.extract(self, binding) if extracting else None
            else:
                reader = getattr(self.lio_memory, 'extract_outcome', None)
                publish_memory, extracted = ((None, None) if not extracting else reader(self, binding) if reader is not None
                                             else (self.lio_memory.extract(self, binding), None))
                if state.text.strip():
                    # R-0 3.2 / 3.3: at most one program line ("not saved", or the one-time diet/mobility hint).
                    from cj_api.lio_memory_command_run import program_line
                    line = program_line(self, binding, text, locale, extracted)
                    if line is not None:
                        state = self._event(binding, state, 'text_delta', '\n\n' + line)
            phase='completion_event'
            state = self._event(binding, state, 'completed')
            if publish_memory is not None:
                phase='memory_publish'
                publish_memory()
        except BudgetExceeded as error:
            state = self._budget_rejection(binding, 'answer')
            _log_run_stopped(binding, state.status, error)
        except ModelMaskFailed as error:
            # A failed RUN hides provisional text. Only the independently reviewed safety
            # lines may stand alone, never an incomplete answer or an unconfirmed write.
            from cj_api.lio_safety_first import lead
            from cj_message.lio_context import answer_locale as fallback_locale
            state = self.runs.snapshot(binding)
            kinds = safety_kinds or notice_kinds or (safety_first_kinds(text) if noticing else ())
            fixed = lead(kinds, text, locale or fallback_locale(text, 'en')).strip() if kinds else ''
            logging.getLogger('cj_usage.audit').warning('LIO_MASK_BLOCKED run_id=%s phase=%s', binding.run_id, phase)
            if fixed and (not state.text or state.text.strip() == fixed):
                if not state.text:
                    state = self._event(binding, state, 'text_delta', fixed)
                state = self._event(binding, state, 'completed')
            else:
                state = self._stop_event(binding, state, 'failed', error)
        except ProviderFailed as error:
            state = self._stop_event(binding, self.runs.snapshot(binding), 'failed', error)
        except CompleteUnsettledAnswer as answer:
            from cj_message.lio_context import UNSETTLED_VISIBLE_ANSWER
            state = self.runs.snapshot(binding)
            complete_answer = answer.complete_answer
            if fact_urls is not None and fact_urls.active:
                complete_answer = fact_urls.fix_whole(complete_answer)
                fact_urls.log()
            # #3076: under a safety lead the visible reply is the lead, a blank line, the answer.
            if safety_lead:
                complete_answer = safety_lead + '\n\n' + complete_answer
            # #3089 step 1: the reviewed lines the worker wrote first are part of what was published (#3080 review 7).
            complete_answer = notice_text + complete_answer
            # Streaming may already have published a prefix of the original.
            if complete_answer.startswith(state.text):
                suffix = complete_answer[len(state.text):]
                if suffix:
                    state = self._event(binding, state, 'text_delta', suffix)
                state = self._record_save_proof(binding, state, save_evidence)
                state = self._event(binding, state, 'effect_committed', UNSETTLED_VISIBLE_ANSWER)
            # The visible reply grants no prior-plan authority to future RUNs.
            state = self._stop_event(binding, state, 'unknown', answer)
        except ProviderUnknown as error:
            state = self._stop_event(binding, self.runs.snapshot(binding), 'unknown', error,
                                     unknown_phase=phase if locale is not None else None)
        return self._finish(receipt, state, proposal_id)

    def _reflect_runtime(self,receipt,binding,state,payload):
        """One original registered model operation; no planning/tools/Memory."""
        try:
            for chunk in self._registered_stream(binding,'model.runtime_reflection.0',
                                                  'model.runtime_reflection.1',payload):
                state=self._event(binding,state,'text_delta',chunk)
            state=self._event(binding,state,'completed')
        except BudgetExceeded as error:
            state = self._budget_rejection(binding, 'answer')
            _log_run_stopped(binding, state.status, error)
        except ProviderFailed as error:
            state = self._stop_event(binding, self.runs.snapshot(binding), 'failed', error)
        except ProviderUnknown as error:
            state = self._stop_event(binding, self.runs.snapshot(binding), 'unknown', error)
        return self._finish(receipt,state)
