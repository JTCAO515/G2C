"""Code-owned registrations over the single accounting engine."""
from cj_strict_json import compact
import cj_trace
from dataclasses import dataclass
import json
import os
from types import MappingProxyType
from typing import Literal
from psycopg import Error as DatabaseError
from cj_run.operation_usage import OperationStore
from cj_run.step_usage import OriginalStepOnly
from cj_run.postgres import CommitUnknown as RunCommitUnknown
from .metered_exit import MeteredExitCore, _PreparedCall, BudgetUnknown
from .postgres import CommitUnknown,RepositoryUnavailable
from .codec import CorruptLedger
from .core import Blocked, Meter, NATIVE4_MODEL_CALLS, NATIVE4_MODEL_OUTPUT, NATIVE4_TOOL_OUTPUT, run_limits


# Canonical mapping from harness model-facing tool names to registered exit operation IDs (#3653 RT-32).
DEFAULT_TOOL_REGISTRATIONS=MappingProxyType({
    'place_search':'tool.place',
    'place_detail':'tool.place',
    'place_route':'tool.place',
    'weather':'tool.weather',
    'fact':'tool.fact',
    'visitor_fact':'tool.visitor_fact',
    'convert_currency':'tool.currency.1',
    'lookup_fact':'tool.lookup_fact',
    'transit_route':'tool.transit.1',
    'search_domain_kb':'tool.search_domain_kb',
    'lookup_local_place':'tool.lookup_local_place',
    'lookup_audio_guide':'tool.lookup_audio_guide',
})
LOCAL_NON_EXIT_TOOL_NAMES=frozenset(('ask_user','make_show_card','edit_trip'))


@dataclass(frozen=True)
class InvocationInput:
    original_bytes: bytes
    materialize: object
    bind_operation: object = None
    receipt: object = None
    tool_output_limit: int | None = None
    on_settled: object = None

    def __post_init__(self):
        if self.tool_output_limit is not None and (type(self.tool_output_limit) is not int or self.tool_output_limit < 1):
            raise ValueError('positive code-owned tool output limit required')


@dataclass(frozen=True)
class Registration:
    kind: Literal['model','tool','memory']
    prepare_input: object


def _model_input(argument):
    from cj_agent.provider import FakeProvider
    messages,system,provider=argument
    # The enabled local provider policy is an execution boundary, not a shape probe.
    if not isinstance(provider,FakeProvider):
        raise BudgetUnknown('registered model adapter permits only FakeProvider')
    try:
        raw=compact({'messages':messages,'system':system})
    except UnicodeError:
        raise BudgetUnknown('registered model input encoding unavailable') from None
    inputs=json.loads(raw)
    def materialize():
        send=provider.stream
        return lambda:send(inputs['messages'],system=inputs['system'])
    return InvocationInput(raw,materialize)


MODEL_REGISTRY=MappingProxyType({
    'model.answer':Registration('model',_model_input),
    'model.draft':Registration('model',_model_input),
    'memory.lio_extract.1':Registration('memory',_model_input),
})


class RegisteredExit(MeteredExitCore):
    MODEL_CALL_LIMIT: int | None = None
    MEMORY_EXTRACTION_RESERVE: int = 0
    TOOL_OUTPUT_LIMITS=MappingProxyType({})

    def __init__(self, config, resolve_meter, *, clock, output_limits, environment, registrations):
        if (environment!='local' or config.unit!='provider_call'
                or set(output_limits)!={'model','tool','memory'}
                or any(type(v) is not int or not 1<=v<=config.max_output for v in output_limits.values())):
            raise ValueError('explicit registered local limits required')
        if registrations is None: raise ValueError('registered adapters required')
        super().__init__(config,resolve_meter,clock=clock)
        self.output_limits=dict(output_limits)
        self.registrations=MappingProxyType(dict(registrations))

    def for_run(self,binding,state): return self

    def _provider_kind(self,registration_id,registration):
        return None

    def supports_registration(self,registration_id):
        """Whether this exit can legally prepare and meter `registration_id` without BudgetUnknown."""
        return registration_id in self.registrations

    def supports_tool(self,registration_id):
        """Whether this exit supports the tool registration (accepts `'tool.foo'` or bare `'foo'`)."""
        if type(registration_id) is not str or not registration_id:
            return False
        reg_id=registration_id if registration_id.startswith('tool.') else 'tool.'+registration_id
        registration=self.registrations.get(reg_id)
        return registration is not None and registration.kind=='tool' and self.supports_registration(reg_id)

    def supported_tool_names(self,tool_to_registration=None,*,local_only_names=frozenset()):
        """Model-facing tool names genuinely supported by this exit (capability intersection, #3653 RT-32)."""
        mapping=DEFAULT_TOOL_REGISTRATIONS if tool_to_registration is None else tool_to_registration
        supported={name for name,reg_id in mapping.items() if self.supports_tool(reg_id)}
        return frozenset(supported | frozenset(local_only_names))

    def filter_tool_definitions(self,definitions,*,tool_to_registration=None,local_only_names=LOCAL_NON_EXIT_TOOL_NAMES):
        """Intersect OpenAI-format tool definitions against the capabilities of this exit."""
        allowed=self.supported_tool_names(tool_to_registration,local_only_names=local_only_names)
        return tuple(
            defn for defn in definitions
            if isinstance(defn,dict) and isinstance(defn.get('function'),dict) and defn['function'].get('name') in allowed
        )

    def read_run_capacity(self,binding,*,guard,max_response_bytes=4096):
        """Read original base limits under caller's live authority; not a permit."""
        from cj_run.step_usage import ledger_scope_for
        account=ledger_scope_for(binding.scope,self.config)
        meter=self._original_meter(binding,account)
        return meter.repo.read_run_capacity(binding.run_id,guard=guard,
            max_response_bytes=max_response_bytes,
            expected_period=(self.config.period_start,self.config.period_end))

    def prepare_result_publication(self,runs,binding):
        """Zero-model original clock. No operation, reserve, claim or ledger write.

        The worker captures this before started/source preparation. Running RUNs
        are never resumed through this path, so a lost clock cannot be reset.
        """
        from cj_run.step_usage import ledger_scope_for
        try:OperationStore(runs,self.config).bind_period_without_operation(binding)
        except (OriginalStepOnly,RunCommitUnknown,DatabaseError):
            raise BudgetUnknown('original zero-model period unavailable') from None
        meter=self._original_meter(binding,ledger_scope_for(binding.scope,self.config))
        try:
            with meter.repo.transaction() as ledger:previous=ledger.last_clock
        except (CommitUnknown,RepositoryUnavailable,CorruptLedger,DatabaseError,Blocked):
            raise BudgetUnknown('original result clock unavailable') from None
        started=self._now(previous)
        return self._deadline(started,started)

    def prepare_operation(self,runs,binding,operation_key,registration_id,argument,*,stage,reserve_final_model=False):
        try: registration=self.registrations[registration_id]
        except KeyError: raise BudgetUnknown('operation adapter is not registered') from None
        provider_kind=self._provider_kind(registration_id,registration)
        prepared_input=registration.prepare_input(argument)
        output_limit=self.output_limits[registration.kind]
        if registration.kind=='tool' and registration_id in self.TOOL_OUTPUT_LIMITS:
            output_limit=min(output_limit,self.TOOL_OUTPUT_LIMITS[registration_id])
        if prepared_input.tool_output_limit is not None:
            if registration.kind!='tool' or prepared_input.tool_output_limit>output_limit:
                raise BudgetUnknown('tool output limit exceeds original registered profile')
            output_limit=prepared_input.tool_output_limit
        if reserve_final_model and registration.kind=='tool':
            from cj_run.step_usage import ledger_scope_for
            from .metered_exit import BudgetExceeded
            meter=self._original_meter(binding,ledger_scope_for(binding.scope,self.config))
            try:
                with meter.repo.transaction() as ledger:
                    available=run_limits(ledger,binding.run_id).output-Meter.output_exposure(ledger,binding.run_id)-self.output_limits['model']
            except (CommitUnknown,RepositoryUnavailable,CorruptLedger,DatabaseError,Blocked):
                raise BudgetUnknown('original tool output capacity unavailable') from None
            if available<1:raise BudgetExceeded(stage)
            output_limit=min(output_limit,available)
        try:
            from .authorization_budget import HK_PRODUCER
            from .sublimits import operation_id
            extra=({'new_id':lambda:operation_id(binding.scope)}
                   if os.environ.get('CJ_M4_BUDGET_PRODUCER')==HK_PRODUCER else {})
            operation=OperationStore(runs,self.config,**extra).create(binding,operation_key,registration_id,
                registration.kind,prepared_input.original_bytes,output_limit)
        except (OriginalStepOnly,RunCommitUnknown,DatabaseError,ValueError):
            raise BudgetUnknown('original operation preparation unavailable') from None
        bind=(None if prepared_input.bind_operation is None else
              lambda guard:prepared_input.bind_operation(operation,guard))
        # #2646: the exact prepared input of this exit, kept for the RUN trace only while the account is traced.
        trace=cj_trace.begin(binding,kind=registration.kind,name=registration_id,raw=prepared_input.original_bytes,
                             step=operation)
        return _PreparedCall(operation,prepared_input.materialize,stage,lambda:runs.valid(binding),
                             receipt=prepared_input.receipt,materialize_with_guard=bind,provider_kind=provider_kind,
                             on_settled=prepared_input.on_settled,trace=trace)

    def stream(self,call):
        """The single accounting stream, observed chunk for chunk when the call carries a trace (#2646)."""
        original=super().stream(call)
        trace=getattr(call,'trace',None)
        return original if trace is None else cj_trace.observe(trace,original)

    def prepare(self,runs,binding,step_key,messages,system,provider):
        registration_id='model.'+step_key
        return self.prepare_operation(runs,binding,registration_id,registration_id,
                                      (messages,system,provider),stage=step_key)


class Native4RegisteredExit(RegisteredExit):
    """Installed only for an operator-qualified account and checked actual Lio4 wire."""
    MODEL_CALL_LIMIT = NATIVE4_MODEL_CALLS
    MEMORY_EXTRACTION_RESERVE = 1
    TOOL_PROVIDERS=MappingProxyType({
        'tool.lio_city.1':'amap',
        'tool.lio_poi2.1':'amap',
        'tool.lio_route.1':'amap',
        'tool.visitor_fact':'local',
        # #3653 RT-32: audited zero-network local KB tools (output capped at NATIVE4_TOOL_OUTPUT).
        'tool.search_domain_kb':'local',
        'tool.lookup_local_place':'local',
        'tool.lookup_audio_guide':'local',
    })
    TOOL_OUTPUT_LIMITS=MappingProxyType({
        'tool.search_domain_kb':NATIVE4_TOOL_OUTPUT,
        'tool.lookup_local_place':NATIVE4_TOOL_OUTPUT,
        'tool.lookup_audio_guide':NATIVE4_TOOL_OUTPUT,
    })

    def __init__(self,*args,output_limits,**kwargs):
        limits={kind:min(value,NATIVE4_TOOL_OUTPUT if kind=='tool'else NATIVE4_MODEL_OUTPUT)
                for kind,value in output_limits.items()}
        super().__init__(*args,output_limits=limits,**kwargs)

    def supports_registration(self,registration_id):
        registration=self.registrations.get(registration_id)
        if registration is None:
            return False
        if registration.kind in ('model','memory'):
            return True
        return registration_id in self.TOOL_PROVIDERS

    def _provider_kind(self,registration_id,registration):
        if registration.kind in ('model','memory'):return 'model'
        try:return self.TOOL_PROVIDERS[registration_id]
        except KeyError:raise BudgetUnknown('native4 tool provider is not registered')from None

    def read_run_capacity(self,binding,*,guard,max_response_bytes=4096):
        from cj_run.step_usage import ledger_scope_for
        account=ledger_scope_for(binding.scope,self.config)
        meter=self._original_meter(binding,account)
        return meter.repo.read_run_capacity_v2(binding.run_id,guard=guard,
            max_response_bytes=max_response_bytes,
            expected_period=(self.config.period_start,self.config.period_end))
