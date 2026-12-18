"""Explicitly injected CLEANUP@1.0 host. Account authorization/barriers are #27."""
from .core import Denied, digest
from .hooks import HookRequest
from .store import CODECS


class Coordinator:
    def __init__(self,store,current_registry,hooks,*,before_execute=None):
        self.before_execute=before_execute
        self.store,self.current_registry,self.hooks=store,current_registry,hooks

    def create(self,operation_id,confirmation_digest,purpose,plan):
        """Host verified explicit confirmation of this exact registry AND selection plan."""
        manifest=self.current_registry()
        self.store.create(operation_id,confirmation_digest,manifest,purpose,tuple(self.hooks),plan)
        return self.query(operation_id)

    def query(self,operation_id):
        return self.audited(operation_id)[0]

    def audited(self,operation_id):
        """Pair progress with the exact manifest audited for this step."""
        # #3031: every target confirmed is final. Its targets/plan are immutable
        # and no step can leave confirmed, so a later registry change cannot
        # widen or resume it: read only, no audit, no write.
        progress=self.store.query(operation_id)
        if progress['status']=='complete':return progress,None
        # Never report an unfinished operation against a stale or drifted registry.
        manifest=self.current_registry()
        self.store.audit(operation_id,manifest)
        return self.store.query(operation_id),manifest

    def request(self,operation_id,target,domain_scope,selection):
        return self._request(self.current_registry(),operation_id,target,domain_scope,selection)

    def planned_request(self,manifest,operation_id,target,selected):
        return self._request(manifest,operation_id,target,selected['domain_scope'],selected['selection'],decode=True)

    def _request(self,manifest,operation_id,target,domain_scope,selection,*,decode=False):
        entry=next((e for e in manifest.entries if e.registry_id==target),None)
        if entry is None or not entry.hook_available:raise Denied('cleanup target unavailable')
        if decode:selection=CODECS[entry.protocol].Selection.from_dict(selection)
        # Stable within the original operation and target; no unknown retry IDs.
        invocation='hook-'+digest((operation_id+'\0'+target).encode('utf-8'))
        return CODECS[entry.protocol].make_request(operation_id=operation_id,invocation_id=invocation,
            subject_digest=self.store.subject_digest,registry_digest=manifest.digest,
            entry_digest=entry.version,target=target,domain_scope=domain_scope,selection=selection)

    def _checked_hook(self,request):
        # Check the subject before query(): drift audit may latch an unfinished operation.
        if request.subject_digest!=self.store.subject_digest:
            raise Denied('operation unavailable')
        if self.query(request.operation_id)['status']=='blocked' or request.target not in self.hooks:
            raise Denied('cleanup hook unavailable')
        return self.hooks[request.target]

    def advance(self,request:HookRequest):
        hook=self._checked_hook(request)
        if self.store.intent(request):
            # Intent COMMIT has completed. A repeat advance never redispatches.
            if self.before_execute is not None:self.before_execute(request)
            result=hook.execute(request)
            self.store.receipt(request,result)
        return self.query(request.operation_id)

    def reconcile(self,request:HookRequest):
        hook=self._checked_hook(request)
        self.store.require_reconciliation(request)
        result=hook.reconcile(request)
        self.store.receipt(request,result)
        return self.query(request.operation_id)
