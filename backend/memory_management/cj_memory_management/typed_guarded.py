"""Typed lifecycle uses B M/T before MEMORY and the existing original ledger."""
from contextlib import nullcontext
from cj_memory.domain import Unavailable
from cj_memory.lifecycle import LifecycleAdapterV2
from .guarded import GuardedService
from .service import apply_in_transaction,query_in_transaction
from .typed import parse_action,TypedEdit


class NotApplied(Exception):
    """#2718: the typed action was certainly not applied (nothing of it committed); `cause` is the original error.

    with_operation re-raises a plain Exception, or withholds with commit_possible=False, only when no commit was
    possible (a possible commit becomes OperationWithheld(commit_possible=True), an unknown commit CommitUnknown).
    A failure after the guarded operation returned (the travel lease's closing check) may follow a durable
    action: it becomes OperationWithheld(commit_possible=True), an unknown outcome."""
    def __init__(self,cause):
        super().__init__('memory action not applied')
        self.cause=cause


def execute(repository,policy,guard,authority,raw,project,*,report_not_applied=False):
    """Apply one typed action. Only `report_not_applied` (the typed HTTP route, #2718) changes what it raises: a
    failure that certainly applied nothing becomes NotApplied, one after the guarded operation returned becomes
    OperationWithheld(commit_possible=True). Other callers (runtime stop-use) see exactly the original errors."""
    state=dict(new=False,returned=False,action_id=None)
    if not report_not_applied:
        return _execute(repository,policy,guard,authority,raw,project,state)
    from cj_memory.domain import CommitUnknown
    from cj_memory.operation import OperationWithheld
    try:
        return _execute(repository,policy,guard,authority,raw,project,state)
    except CommitUnknown:
        raise
    except Exception as error:
        if state['returned'] or (isinstance(error,OperationWithheld) and error.commit_possible):
            if isinstance(error,OperationWithheld):raise
            raise OperationWithheld('lease_close',state['action_id'],True) from error
        if not state['new']:
            # The probe did not show this action ID absent (it failed, or an earlier request stored it): an earlier
            # request may have applied it, so the outcome stays unknown.
            raise
        raise NotApplied(error) from error


def _execute(repository,policy,guard,authority,raw,project,state):
    action=parse_action(raw)
    state['action_id']=action.action_id
    if authority.repository.scope!=repository.scope:
        raise Unavailable('typed lifecycle owner binding mismatch')
    probe=GuardedService(repository,manual_policy=policy)
    exists=probe.with_operation(guard,lambda context:b'1' if context.query(action.action_id) is not None else b'0')==b'1'
    state['new']=not exists
    held=(authority.hold_current(action.context)
          if isinstance(action,TypedEdit) and action.context is not None and not exists else nullcontext(None))
    with held as lease:
        def check(current):
            if isinstance(current,TypedEdit) and current.context is not None:
                if lease is None or lease.context!=current.context:
                    raise Unavailable('original current-context lease required for typed edit')
                lease.check()
        adapter=LifecycleAdapterV2(lambda value:parse_action(value).action_id,
            lambda transaction,value:apply_in_transaction(transaction,parse_action(value),policy,check),
            query_in_transaction)
        service=GuardedService(repository,manual_policy=policy,lifecycle_adapter=adapter)
        result=service.with_operation(guard,lambda context:project(context.apply(raw)))
        state['returned']=True
    return result


def query(repository,policy,guard,action_id,project):
    return GuardedService(repository,manual_policy=policy).with_operation(
        guard,lambda context:project(context.query(action_id)))
