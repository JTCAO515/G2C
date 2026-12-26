"""Local typed MEMORY API; canonical AUTH/operation and B-owned current leases."""
from cj_strict_json import compact
import json
import logging
import os
from datetime import datetime,timezone
from pathlib import Path
from fastapi import Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from cj_api.app import create_app
from cj_api.generated import (MemorySaveV2Response,MemoryReceiptV2Response,MemoryDetailV2Response,
    MemoryListV2Response,MemoryManagementApplyV2Response,MemoryManagementReceiptV2Response,
    MemoryDetailV3Response,MemoryListV3Response)
from cj_api.composition import CompositionUnavailable
from cj_api.local_app import (LocalDatabase,scope_for,ISSUER,AUDIENCE,KEY_ID,InvitedSubjects)
from cj_api.memory_boundary import (MemoryBoundary,MemoryBinding,MemoryAccessBlocked,
                                    MemorySourceRejected,build_memory_boundary)
from cj_api.message_routes import BodyError,_body_error,_error,_require_octets,_stream_octets,_token
from cj_auth.interfaces import AdmissionStatus,AdmissionReason,Fact
from cj_auth.jwt_adapter import JWTConfiguration,StaticPublicKeys,VerificationKey
from cj_auth.account_revocation import AccountRevocationAccess
from cj_api.local_account_admission_v2 import retired_for
from cj_message.travel_reference import MessageContextAuthority
from .domain import Service,InvalidInput,Conflict
from .postgres import Repository
from .typed import parse_manual
from .typed_local import TypedConfiguration


def failure_fields(write,error):
    """(status, code, category, outcome, recovery) for an error of one typed MEMORY request.

    #2718: a management or stop-use action that certainly did not apply (NotApplied, see
    cj_memory_management.typed_guarded) is a failed outcome, never an unknown one: its receipt stays absent and the
    traveler may act again. Its cause keeps the access/conflict/input mapping; a changed travel context is a conflict;
    anything else is an unavailable dependency. Every other failed write remains an unknown outcome to reconcile."""
    from cj_memory_management.typed_guarded import NotApplied
    applied=not isinstance(error,NotApplied)
    if not applied:error=error.cause
    if isinstance(error,MemoryAccessBlocked):
        decision=error.decision
        if decision is not None and decision.status is AdmissionStatus.UNKNOWN:
            return 503,'ACCESS_UNKNOWN','access','unknown' if applied else 'failed','retry_safe_read'
        status=401 if decision is not None and decision.reason is AdmissionReason.IDENTITY_INVALID else 403
        return status,'ACCESS_DENIED','access','failed','do_not_retry'
    if isinstance(error,Conflict):return 409,'MEMORY_CONFLICT','conflict','failed','do_not_retry'
    if isinstance(error,InvalidInput) and write:return 400,'INVALID_INPUT','input','failed','do_not_retry'
    if not applied:
        from cj_message.auth_boundary import IdentityChanged
        from cj_run.core import Denied as ContextDenied
        if isinstance(error,IdentityChanged):return 403,'ACCESS_DENIED','access','failed','do_not_retry'
        if isinstance(error,ContextDenied):return 409,'MEMORY_CONFLICT','conflict','failed','do_not_retry'
        return 503,'MEMORY_UNAVAILABLE','dependency','failed','retry_safe_read'
    return (503,'MEMORY_OUTCOME_UNKNOWN' if write else 'MEMORY_UNAVAILABLE','dependency','unknown',
            'reconcile_original' if write else 'retry_safe_read')


def audit_failure(kind,error,status,code,outcome):
    """#2718: one line per dependency failure, class names and stage only (no IDs, text or messages)."""
    cause=getattr(error,'cause',None)
    logging.getLogger('cj_usage.audit').warning(
        'MEMORY_API_FAILURE kind=%s status=%s code=%s outcome=%s error_class=%s cause_class=%s stage=%s',
        kind,status,code,outcome,type(error).__name__,type(cause).__name__ if cause is not None else '-',
        getattr(cause if cause is not None else error,'stage','-'))


class _RequestBoundary(MemoryBoundary):
    def __init__(self, original, authority, *, title_projection=None):
        super().__init__(original.checker,original.resolve_binding,original.source_policy,original.modules)
        self.authority=authority
        self.title_projection=title_projection

    def _command(self, kind, argument):
        return parse_manual(argument) if kind=='save' else None

    def _context_value(self, context, kind, argument):
        if kind=='updates':return context.memory_updated_at()
        if kind=='save':return context.save_manual_typed(argument,self.authority)
        if self.title_projection is not None:
            return context.project_titles(kind,argument,self.title_projection)
        return super()._context_value(context,kind,argument)


def _require_typed_host(configuration,max_body_bytes,max_response_bytes):
    if (os.environ.get('CJ_ENV')!='local' or type(configuration) is not TypedConfiguration
            or type(max_body_bytes) is not int or not 1<=max_body_bytes<=32768
            or type(max_response_bytes) is not int or max_response_bytes<1):
        raise CompositionUnavailable('explicit bounded local typed MEMORY host required')


def create_local_typed_app(*,conninfo_path,auth_dir,configuration,max_body_bytes=32768,max_response_bytes=1_000_000):
    _require_typed_host(configuration,max_body_bytes,max_response_bytes)
    app=create_app()
    _register_typed_routes(app,database=LocalDatabase(conninfo_path,travel_context=True),auth_dir=auth_dir,
        configuration=configuration,max_body_bytes=max_body_bytes,max_response_bytes=max_response_bytes)
    return app


def register_typed_routes(app,*,database:LocalDatabase,auth_dir,configuration:TypedConfiguration,
                          max_body_bytes=32768,max_response_bytes=1_000_000,
                          account_roster=False,template_subject=None):
    """Install existing v2 routes using the trusted host's scoped runtime database.

    The host constructs the database with travel capability and its original
    transaction guard; request fields never select a database or grant rights.
    AUTH, account retirement, source policy and current leases stay route-owned.
    """
    _require_typed_host(configuration,max_body_bytes,max_response_bytes)
    if type(account_roster) is not bool:
        raise CompositionUnavailable('explicit account roster flag required')
    _register_typed_routes(app,database=database,auth_dir=auth_dir,configuration=configuration,
        max_body_bytes=max_body_bytes,max_response_bytes=max_response_bytes,
        account_roster=account_roster,template_subject=template_subject)


def _register_typed_routes(app,*,database,auth_dir,configuration,max_body_bytes,max_response_bytes,
                           account_roster=False,template_subject=None):
    auth_dir=Path(auth_dir)
    keys=StaticPublicKeys({KEY_ID:VerificationKey('RS256',(auth_dir/'public.pem').read_bytes())})
    roster_db=database if account_roster else None
    invited=(InvitedSubjects(auth_dir/'invited.json') if roster_db is None
             else InvitedSubjects(auth_dir/'invited.json',roster_database=roster_db))

    def _profile_subject(principal):
        if principal.subject in configuration.collection.profiles:
            return principal.subject
        if (account_roster and template_subject is not None
                and template_subject in configuration.collection.profiles
                and invited._roster_active(principal) is Fact.YES):
            return template_subject
        return None

    def resolve(principal, *, provision=True):
        key=_profile_subject(principal)
        if key is None:
            raise MemorySourceRejected()
        scope=scope_for(principal.issuer,principal.subject)
        if provision:
            with database.connect(scope) as conn:
                if conn.execute('SELECT 1 FROM cj_memory_scope WHERE scope=%s',(scope,)).fetchone() is None:
                    conn.execute('INSERT INTO cj_memory_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING',(scope,))
        repository=Repository(lambda:database.connect(scope),scope,
            transaction_binder=lambda conn,cur:conn.bind_scope(cur),typed_context=True)
        return MemoryBinding(scope,Service(repository,manual_policy=configuration.policy(key)))

    def policy(principal,scope,kind,command,raw,stage):
        if command is None:return True
        with database.connect(scope) as conn:
            stored=conn.execute('SELECT original_input FROM cj_memory_operation WHERE scope=%s AND operation_id=%s',
                                (scope,command.operation_id)).fetchone()
        if stored is not None and bytes(stored[0])==raw:return True
        key=_profile_subject(principal)
        if key is None:return False
        return configuration.collection.profiles[key].expires_at>datetime.now(timezone.utc)

    boundary=build_memory_boundary(environment='local',jwt_configuration=JWTConfiguration(ISSUER,AUDIENCE,'RS256',0),
        verification_keys=keys,access_provider=AccountRevocationAccess(invited,retired_for(database)),
        resolve_binding=resolve,source_policy=policy)

    def query(request,fields):
        pairs=list(request.query_params.multi_items());value=dict(pairs)
        if (set(value)!=set(fields) or len(pairs)!=len(value)
                or any(not v.strip() or len(v)>4096 for v in value.values())):
            raise InvalidInput('exact bounded query fields required')
        for v in value.values():v.encode('utf-8')
        return value

    def private_item(item):
        command=item.command
        value=json.loads(command.raw)
        value.pop('version',None);value.pop('context_id',None)
        value.pop('context_kind',None);value.pop('context_version',None)
        value['context']=(None if command.extent=='long_term' else
            dict(kind=command.context_kind,id=command.context_id,
                 expected_version=command.context_version if command.schema_version==2 else None))
        return dict(command=value,version=item.version,status=item.status,recorded_at=item.recorded_at.isoformat())

    def project(request,kind,value,*,titles=None):
        def titled_item(item):
            result=private_item(item)
            result['title']=titles.get(item.command.item_id)
            return result

        render=private_item if titles is None else titled_item
        if kind in ('save','query'):
            result={'receipt':None if value is None else value.__dict__}
        elif kind in ('manage','withdraw','management_query'):
            result={'receipt':None if value is None else dict(action_id=value.operation_id,item_id=value.item_id,
                version=value.version,status=value.status,input_sha256=value.input_sha256)}
        elif kind=='detail':result={'item':None if value is None else render(value)}
        elif kind=='list':result={'items':[render(item) for item in value]}
        else:raise ValueError('unsupported typed projection')
        version='MEMORY-result.2' if titles is None else 'MEMORY-result.3'
        raw=compact(dict(version=version,request_id=request.state.request_id,**result), allow_nan=True)
        models={'save':MemorySaveV2Response,'query':MemoryReceiptV2Response,'detail':MemoryDetailV2Response,
                'list':MemoryListV2Response,'manage':MemoryManagementApplyV2Response,
                'withdraw':MemoryManagementApplyV2Response,'management_query':MemoryManagementReceiptV2Response}
        if titles is not None:
            models.update(detail=MemoryDetailV3Response,list=MemoryListV3Response)
        models[kind].model_validate_json(raw,strict=True)
        if len(raw)>max_response_bytes:raise ValueError('private output exceeds explicit limit')
        return raw

    def failure(request,write,error,kind):
        status,code,category,outcome,recovery=failure_fields(write,error)
        if status>=500:audit_failure(kind,error,status,code,outcome)
        return _error(request,status,code,category,outcome,recovery)

    async def invoke(request,kind,argument,*,with_titles=False):
        token=_token(request)
        if token is None:return _error(request,401,'ACCESS_DENIED','access','failed','do_not_retry')
        def operation():
            first=boundary.checker.check(token)
            if first.status is not AdmissionStatus.ALLOWED:raise MemoryAccessBlocked(first)
            principal=first.principal;scope=scope_for(principal.issuer,principal.subject)
            if kind=='save':
                # #3019: no manual save for a formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on, refused
                # before anything is read or written (403 ACCESS_DENIED, do_not_retry). Off: nothing is read here.
                from cj_api.signin_pool_memory import memory_off
                if memory_off(scope):raise MemoryAccessBlocked()
            def admit():
                current=boundary.checker.check(token)
                if current.status is not AdmissionStatus.ALLOWED or current.principal!=principal:
                    raise MemoryAccessBlocked(current)
                return current.principal
            authority=MessageContextAuthority(database.message_repository(scope),admit)
            if kind in ('manage','withdraw','management_query'):
                from cj_memory_management.typed_guarded import execute,query as query_management
                def guard(stage):return admit(),scope
                service=resolve(principal).service
                if kind=='management_query':
                    return query_management(service.repository,service.manual_policy,guard,argument,
                                            lambda value:project(request,kind,value))
                from cj_memory.typed import decode
                version=decode(argument).get('version')
                expected='MEMORY-STOP-USE@2' if kind=='withdraw' else 'MEMORY-management.2'
                if version!=expected:raise InvalidInput('typed operation endpoint/version mismatch')
                return execute(service.repository,service.manual_policy,guard,authority,argument,
                               lambda value:project(request,kind,value),report_not_applied=True)
            if with_titles:
                return _RequestBoundary(boundary,authority,
                    title_projection=lambda value,titles:project(request,kind,value,titles=titles)
                    ).invoke(token,kind,argument,lambda raw:raw)
            return _RequestBoundary(boundary,authority).invoke(token,kind,argument,lambda value:project(request,kind,value))
        try:return Response(content=await run_in_threadpool(operation),media_type='application/json')
        except Exception as error:return failure(request,kind in ('save','manage','withdraw'),error,kind)

    async def write(request,kind):
        try:
            _require_octets(request);query(request,());raw=await _stream_octets(request,max_body_bytes)
        except BodyError as exc:return _body_error(request,exc)
        except (InvalidInput,UnicodeError):return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
        return await invoke(request,kind,raw)

    @app.post('/v2/memories')
    async def save(request:Request):return await write(request,'save')

    @app.post('/v2/memory-management-actions')
    async def manage(request:Request):return await write(request,'manage')

    @app.post('/v2/memory-withdrawal-actions')
    async def withdraw(request:Request):return await write(request,'withdraw')

    @app.get('/v2/memory-management-receipts')
    async def management_receipt(request:Request):
        try:value=query(request,('action_id',))
        except (InvalidInput,UnicodeError):return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
        return await invoke(request,'management_query',value['action_id'])

    @app.get('/v2/memory-receipts')
    async def receipt(request:Request):
        try:value=query(request,('operation_id',))
        except (InvalidInput,UnicodeError):return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
        return await invoke(request,'query',value['operation_id'])

    async def detail_read(request,with_titles):
        try:value=query(request,('item_id',))
        except (InvalidInput,UnicodeError):return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
        return await invoke(request,'detail',value['item_id'],with_titles=with_titles)

    async def list_read(request,with_titles):
        try:
            value=query(request,('after','limit') if 'after' in request.query_params else ('limit',));limit=int(value['limit'])
            if str(limit)!=value['limit'] or not 1<=limit<=100:raise InvalidInput('page bound')
        except (InvalidInput,ValueError,UnicodeError):return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
        return await invoke(request,'list',(value.get('after'),limit),with_titles=with_titles)

    @app.get('/v2/memory-items')
    async def detail(request:Request):return await detail_read(request,False)

    @app.get('/v2/memories')
    async def listing(request:Request):return await list_read(request,False)

    @app.get('/v3/memory-items')
    async def detail_titled(request:Request):return await detail_read(request,True)

    @app.get('/v3/memories')
    async def listing_titled(request:Request):return await list_read(request,True)

    mode = os.environ.get('CJ_ME_MEMORY_UPDATES', 'off')
    if mode not in ('on', 'off'):
        raise CompositionUnavailable('invalid CJ_ME_MEMORY_UPDATES')
    if mode == 'on':
        # Reuse the same admission and policy. This read must not create a scope.
        reader = MemoryBoundary(boundary.checker, lambda p: resolve(p, provision=False),
                                boundary.source_policy, boundary.modules)
        updates = _RequestBoundary(reader, None)

        @app.get('/v4/me/memory-updates')
        async def memory_updates(request: Request):
            if request.query_params:
                return _error(request,400,'INVALID_INPUT','input','failed','do_not_retry')
            token = _token(request)
            if token is None:
                return _error(request,401,'ACCESS_DENIED','access','failed','do_not_retry')

            def encode(moment):
                stamp = None if moment is None else moment.astimezone(timezone.utc).isoformat(timespec='microseconds')
                raw = compact(dict(version='ME-MEMORY-UPDATES.1', request_id=request.state.request_id,
                                   memory_updated_at=stamp))
                if len(raw)>max_response_bytes:
                    raise ValueError('private output exceeds explicit limit')
                return raw

            try:
                raw = await run_in_threadpool(updates.invoke, token, 'updates', None, encode)
                return Response(content=raw, media_type='application/json')
            except Exception as error:
                return failure(request,False,error,'updates')
