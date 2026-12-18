"""Synchronous request-lifetime seam; AUTH decisions remain trusted host policy."""
from contextlib import contextmanager
import inspect
import threading
from .domain import Command, CommitUnknown, Conflict, Unavailable


class OperationWithheld(Exception):
    """No private result may be published. Metadata is for trusted composition only."""
    def __init__(self, stage, operation_id=None, commit_possible=False):
        super().__init__('memory operation unavailable')
        self.stage = stage
        self.operation_id = operation_id
        self.commit_possible = commit_possible
        self.recovery = 'reconcile_original' if commit_possible else 'withhold'


class OperationContext:
    """Issued only inside with_operation; no raw repository or authorization mutator."""
    def __init__(self, service, state):
        self._service, self._state = service, state

    def _check(self):
        s = self._state
        if s.get('lifecycle_busy', False):
            s['blocked'] = True
            raise RuntimeError('lifecycle adapter cannot reenter request context')
        if (not s['active'] or s['blocked'] or s.get('consuming', False)
                or threading.get_ident() != s['thread']):
            raise RuntimeError('memory context expired or used outside request thread')

    def save(self, raw):
        self._check()
        # One write per request preserves an unambiguous original reconcile identity.
        if self._state['operation_id'] is not None:
            raise RuntimeError('one save per operation context')
        c = Command.parse(raw)
        self._state['operation_id'] = c.operation_id
        self._state['writing'] = True
        try:
            return self._service.save(raw)
        finally:
            self._state['writing'] = False

    def save_manual(self, raw):
        self._check()
        if self._state['operation_id'] is not None:
            raise RuntimeError('one save per operation context')
        from .manual import parse_manual
        c = parse_manual(raw)
        self._state['operation_id'] = c.operation_id
        self._state['writing'] = True
        try:
            return self._service.save_manual(raw)
        finally:
            self._state['writing'] = False

    def query(self, operation_id):
        self._check()
        return self._service.query(operation_id)

    def save_manual_typed(self, raw, authority=None):
        self._check()
        if self._state['operation_id'] is not None:
            raise RuntimeError('one save per operation context')
        from .typed import parse_manual
        command = parse_manual(raw)
        self._state['operation_id'] = command.operation_id

        def mark_write():
            self._state['writing'] = True

        try:
            return self._service.save_manual_typed(raw, authority, self._state['principal'], mark_write=mark_write)
        finally:
            self._state['writing'] = False

    def groups(self):
        self._check()
        return self._service.groups()

    def list_items(self, after=None, limit=50):
        self._check()
        return self._service.list_items(after, limit)

    def detail(self, item_id):
        self._check()
        return self._service.detail(item_id)

    def memory_updated_at(self):
        self._check()
        with self._service.repository.transaction() as tx:
            return tx.memory_updated_at()

    def project_titles(self, kind, argument, encode):
        """Encode one source-current read under the existing guarded scope lock."""
        self._check()
        from .title_projection import derive_title

        def eligible(tx, item):
            if item.status != 'active':
                return False
            try:
                return tx.source(item.command)
            except Unavailable:
                # The owner may still inspect the old item, but it cannot gain
                # a derived label from an unavailable approval/source revision.
                return False

        previous = self._state.get('consumption_fence')
        with self._service.repository.transaction() as tx:
            epoch = tx.lock_scope()
            if kind == 'detail':
                value = tx.legacy_detail(argument)
                items = [] if value is None else [value]
            elif kind == 'list':
                value = items = tx.legacy_list_items(*argument)
            else:
                raise ValueError('title projection is read-only')
            current = [item for item in items if eligible(tx, item)]
            titles = {item.command.item_id: derive_title(item.command) for item in current}

            def fence(held):
                if previous is not None:
                    previous(held)
                if held.lock_scope() != epoch:
                    raise Conflict('memory title snapshot changed')
                for item in current:
                    if held.detail(item.command.item_id) != item or not eligible(held, item):
                        raise Unavailable('memory title source changed before publication')

            self._state['consumption_fence'] = fence
            self._state['consuming'] = True
            try:
                return encode(value, titles)
            finally:
                self._state['consuming'] = False

    def apply_lifecycle(self, original_utf8):
        """Apply one trusted lifecycle action using the existing guarded transaction."""
        self._check()
        from .lifecycle import apply_lifecycle
        return apply_lifecycle(self._service, self._state, original_utf8)

    def query_lifecycle(self, action_id):
        """Read only the original lifecycle action receipt; never initiate retry."""
        self._check()
        from .lifecycle import query_lifecycle
        return query_lifecycle(self._service, self._state, action_id)

    def consume_current(self, subject, context_id, consumer, *, max_result_bytes):
        """Synchronously consume current memory under its original scope lock."""
        self._check()
        from .consumption import consume_current
        return consume_current(self._service, self._state, subject, context_id,
                               consumer, max_result_bytes=max_result_bytes)

    def consume_current_typed(self,subject,context,consumer,*,max_result_bytes):
        self._check()
        from .consumption import consume_current_typed
        return consume_current_typed(self._service,self._state,subject,context,consumer,
                                     max_result_bytes=max_result_bytes)

    def effective(self, subject, context_id=None):
        self._check()
        return self._service.effective(subject, context_id)


def with_operation(service, guard, operation):
    """guard(stage) -> (existing TrustedPrincipal, server scope), freshly checked.

    Only CJ005 trusted composition supplies either callable. operation(ctx) must
    synchronously return fully encoded JSON bytes; it must not send/stream/store a
    private projection itself. No coroutine, generator or deferred response escapes.
    """
    from cj_auth.interfaces import TrustedPrincipal
    state = dict(active=True, thread=threading.get_ident(), operation_id=None,
                 commit_possible=False, writing=False, blocked=False)
    bound = None
    repository = service.repository
    manual_policy = service.manual_policy
    lifecycle_adapter = service.lifecycle_adapter

    def check(stage):
        nonlocal bound
        try:
            if state['blocked']:
                raise ValueError('request already withheld')
            current = guard(stage)
            if (type(current) is not tuple or len(current) != 2
                    or type(current[0]) is not TrustedPrincipal
                    or type(current[1]) is not str or not current[1]
                    or current[1] != repository.scope
                    or service.repository is not repository
                    or service.manual_policy is not manual_policy
                    or service.lifecycle_adapter is not lifecycle_adapter):
                raise ValueError('invalid trusted binding')
            if bound is None:
                bound = current
                state['principal'] = current[0]
            elif current != bound:
                raise ValueError('binding changed')
        except BaseException:
            # Cancellation/interruption is also a sticky boundary failure.
            state['blocked'] = True
            raise OperationWithheld(stage, state['operation_id'], state['commit_possible']) from None

    class GuardedRepository:
        scope = repository.scope

        @contextmanager
        def transaction(self):
            check('transaction')
            try:
                with repository.transaction() as tx:
                    check('transaction_ready')
                    yield tx
                    # Inside the DB transaction, after domain work and BEFORE commit.
                    check('precommit')
                    fence = state.get('consumption_fence')
                    if fence is not None:
                        fence(tx)  # After fresh AUTH, still inside the original lock/transaction.
                    if state['writing']:
                        state['commit_possible'] = True
                check('private_return')
            except CommitUnknown:
                state['blocked'] = True
                raise
            except BaseException as exc:
                if not isinstance(exc, Exception):
                    state['blocked'] = True
                    raise OperationWithheld('interrupted', state['operation_id'],
                                            state['commit_possible']) from None
                raise

    try:
        check('entry')
        context = OperationContext(type(service)(GuardedRepository(), manual_policy=manual_policy,
                                                lifecycle_adapter=lifecycle_adapter), state)
        result = operation(context)
        if type(result) is not bytes:
            if inspect.iscoroutine(result): result.close()
            raise TypeError('operation must return fully encoded JSON bytes')
        # Serialize inside lifetime, then recheck the identical principal and scope.
        check('return')
        return result
    except OperationWithheld:
        raise
    except BaseException as exc:
        if state['commit_possible'] or isinstance(exc, CommitUnknown):
            raise OperationWithheld('result_unavailable', state['operation_id'], True) from None
        if not isinstance(exc, Exception):
            raise OperationWithheld('interrupted', state['operation_id'], False) from None
        raise
    finally:
        state['active'] = False
