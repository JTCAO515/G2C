"""Explicit Lio4 admission and projection; never relabel an old original."""
import json
import re
from typing import Literal

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from cj_message.demo_dialogue import LIO_VERSION_V4,LIO_CHAT_PATTERN,message_id
from cj_message import lio_muted_reminders
from cj_message.domain import InvalidInput,Unavailable
from cj_run.core import Binding
from cj_agent.run_timing import accepted
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from cj_needs.domain import decode,InvalidInput as InvalidProfileInput
from cj_trip.domain import Conflict as TripConflict,Denied as TripDenied

from .lio_dialogue_routes import _failure,_json,_query,_message,_receive_lio_i18n
from .message_routes import BodyError,_read_body,_token,message_failure
from .lio_exploration_policy import _Group
from .lio_exploration_factors import BY_KEY

PRESENTATION='lio_presentation.1:'
PROGRESS='lio_progress.1:'
LOCAL_SUPPORT_EFFECT='lio_local_support_open.1'
LOCAL_SUPPORT_ACTION_VERSION='LIO-local-support-action.1'


def merged_presentation(sections):
    parts=[segment['text'] for segment in sections['segments']]
    parts += [group['question']+'\n'+' / '.join(option['display_text'] for option in group['options']) for group in sections['question_groups']]
    parts += [notice['text'] for notice in sections['notices']]
    if sections['exits']:parts.append(' / '.join(button['display_text'] for button in sections['exits']))
    return '\n\n'.join(parts)


class _DTO(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid')


class _Segment(_DTO):
    purpose:Literal['response','direction','question','notice','summary']
    text:str=Field(min_length=1,max_length=12000)


class _Exit(_DTO):
    id:str=Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')
    display_text:str=Field(min_length=1,max_length=500)
    send_text:str=Field(min_length=1,max_length=500)


class _Presentation(_DTO):
    segments:list[_Segment]=Field(max_length=32)
    question_groups:list[_Group]=Field(max_length=4)
    # WP4 has no code-produced weather/opening notice source yet. A new typed
    # WP8 notice projection must be supplied before nonempty records are read.
    notices:list=Field(max_length=0)
    exits:list[_Exit]=Field(max_length=4)


def _presentation(state,locale):
    empty=dict(segments=[],question_groups=[],notices=[],exits=[])
    if state is None or state.status!='completed':return empty
    values=[effect.removeprefix(PRESENTATION) for effect in state.effects if effect.startswith(PRESENTATION)]
    if not values:return empty
    # This is persisted data, not an arbitrary object accepted from the client.
    try:value=_Presentation.model_validate(decode(values[-1].encode()))
    except (ValidationError,InvalidProfileInput) as error:
        raise Unavailable('stored exploration presentation unavailable') from error
    keys=[group.factor_key for group in value.question_groups]
    if len(set(keys))!=len(keys) or not set(keys)<=BY_KEY.keys():
        raise Unavailable('stored exploration question factors unavailable')
    for group in value.question_groups:
        ids=[option.id for option in group.options]
        if len(set(ids))!=len(ids) or any(not key.startswith(group.factor_key+'.') for key in ids):
            raise Unavailable('stored exploration options unavailable')
    return value.model_dump()


def _progress(state,locale):
    if state is not None and state.status not in ('queued','running'):return None
    values=[] if state is None else [effect.removeprefix(PROGRESS) for effect in state.effects if effect.startswith(PROGRESS)]
    if values:
        value=json.loads(values[-1])
        if not isinstance(value,dict):raise Unavailable('stored exploration progress unavailable')
        kind=value.get('kind')
        expected={'kind','text','duration_days'} if kind=='planning_started' else {'kind','text'}
        if (kind not in ('waiting','planning_started') or value.keys()!=expected or
                not isinstance(value['text'],str) or not value['text'].strip()):
            raise Unavailable('stored exploration progress unavailable')
        if kind=='planning_started' and (type(value['duration_days']) is not int or not 1<=value['duration_days']<=366):
            raise Unavailable('stored planning duration unavailable')
        return value
    return dict(kind='waiting',text='正在看看你的旅行想法。' if locale=='zh' else 'Looking at your travel ideas.')


def timeline(boundary,resolve_runs,trip_cards,memory_cards,profile_cards,token,cid,before):
    def read(context):
        def project():
            page=context.lio_exploration_timeline(cid,before)
            bindings=[Binding(context.scope,page.conversation_id,page.generation,item.message_id,item.run_id,item.sequence)
                      for item in page.messages]
            states=resolve_runs(context.scope).lio_timeline(bindings)
            messages=[]
            for item,binding,(state,expired) in zip(page.messages,bindings,states,strict=True):
                # Actual4 needs its explicit rich receipt/history consumer.
                # An old reader still cannot interpret a new writer outcome.
                if item.protocol==LIO_VERSION_V4 and not trip_cards.rich:
                    if state is not None and state.draft_outcome is not None:
                        raise Unavailable('rich itinerary requires its explicit reader')
                    trip=None
                else:
                    trip=trip_cards.read(token,binding,protocol=item.protocol,locale=item.locale)
                memory=(memory_cards.project(context,token,item.message_id,item.run_id)
                        if memory_cards is not None and state is not None and state.status=='completed' else None)
                # Native4 stores the deterministic identity as real sections.
                # Only legacy originals need the historical read-time override.
                value=_message(item,state,expired=expired,trip=trip,memory=memory,
                               identity=item.protocol!=LIO_VERSION_V4)
                sections=_presentation(state,item.locale)
                # Until the new producer publishes sections, preserve the real
                # plain answer rather than showing an empty replacement bubble.
                if not sections['segments'] and value['answer']:
                    sections=dict(sections,segments=[dict(purpose='response',text=value['answer'])])
                if any(sections.values()) and merged_presentation(sections)!=value['answer']:
                    raise Unavailable('filtered answer differs from stored exploration presentation')
                profile=profile_cards.project(context,token,binding,state,item.locale)
                messages.append(dict(value,**sections,profile=profile,progress=_progress(state,item.locale)))
            if context.lio_exploration_timeline(cid,before)!=page:
                raise Unavailable('exploration page changed during projection')
            return dict(version='LIO-timeline.4',conversation_id=page.conversation_id,
                        messages=messages,next_before=page.next_before)
        # Reuse the canonical MESSAGE lock through C projections and final AUTH.
        return context.with_lio_timeline_projection(project)
    return boundary.with_history_context(token,read)


def _trip_history(boundary,trip_cards,token,cid,before):
    from .lio_trip_routes import _history
    if not trip_cards.rich:raise Unavailable('explicit rich itinerary reader required')

    def read(context):
        def project():
            if context.lio_exploration_timeline(cid,None).conversation_id!=cid:
                raise InvalidInput('original conversation required')
            raw=trip_cards.boundary.with_operation(token,lambda trip_context:_history(trip_context,before,cid,rich=True))
            return json.loads(raw)
        return context.with_lio_timeline_projection(project)
    return boundary.with_history_context(token,read)


def _local_support_action(boundary,resolve_runs,token,cid,mid):
    def read(context):
        def project():
            stored=context.query_lio_message(mid)
            if stored is None or stored.receipt.conversation_id!=cid:
                return _failure(404)
            original=stored.receipt
            binding=Binding(context.scope,cid,original.generation,mid,original.run_id,original.sequence)
            (state,expired),=resolve_runs(context.scope).lio_timeline([binding])
            action=None
            if not expired and state is not None and state.status=='completed' and LOCAL_SUPPORT_EFFECT in state.effects:
                action='open_local_support'
            current=context.query_lio_message(mid)
            if current is None or current.receipt!=original:
                raise Unavailable('original message changed during local support projection')
            return _json(dict(version=LOCAL_SUPPORT_ACTION_VERSION,conversation_id=cid,message_id=mid,action=action))
        return context.with_lio_timeline_projection(project)
    return boundary.with_history_context(token,read)


def register_lio_exploration_routes(app,boundary,resolve_runs,trip_cards,profile_cards,*,prepare_scope,memory_cards=None):
    from .lio_timeline_status import register_timeline_status
    register_timeline_status(app,boundary,resolve_runs)
    from .lio_place_check_route import register_place_checks
    register_place_checks(app,boundary)
    @app.post('/v4/lio/messages')
    async def send(request:Request):
        token=_token(request)
        if token is None:return _failure(401)
        try:
            raw=await _read_body(request,16384)
            muted=lio_muted_reminders.from_request(request)
            from .i18n_locales import i18n_7lang_enabled
            if i18n_7lang_enabled():
                receipt=await run_in_threadpool(_receive_lio_i18n,boundary,token,raw,prepare_scope=prepare_scope,version=LIO_VERSION_V4,muted=muted)
            else:
                receipt=await run_in_threadpool(boundary.receive_lio,token,raw,prepare_scope=prepare_scope,version=LIO_VERSION_V4,**({'muted':muted} if muted else {}))
        except BodyError as error:return _failure(error.status)
        except Exception as error:return _failure(message_failure(request,error,True).status_code)
        accepted(receipt.message_id)
        return _json(dict(version='LIO-message-receipt.4',message_id=receipt.message_id,conversation_id=receipt.conversation_id))

    @app.get('/v4/lio/messages')
    async def lookup(request:Request):
        token=_token(request)
        if token is None:return _failure(401)
        try:
            params=_query(request,('message_id','input_sha256'))
            mid=message_id(params['message_id']);digest=params['input_sha256']
            if re.fullmatch('[0-9a-f]{64}',digest) is None:raise InvalidInput('original digest required')
            receipt=await run_in_threadpool(boundary.query_lio,token,mid)
        except (ValueError,UnicodeError):return _failure(400)
        except Exception as error:return _failure(message_failure(request,error,False).status_code)
        value=None
        if receipt is not None:
            if receipt.protocol!=LIO_VERSION_V4:return _failure(400)
            if receipt.input_sha256!=digest:return _failure(409)
            value=dict(version='LIO-message-receipt.4',message_id=receipt.message_id,conversation_id=receipt.conversation_id)
        return _json(dict(version='LIO-message-lookup.4',receipt=value))

    @app.get('/v4/lio/timeline')
    async def history(request:Request):
        token=_token(request)
        if token is None:return _failure(401)
        try:
            params=_query(request,(),('conversation_id','before'))
            cid=params.get('conversation_id');before=params.get('before')
            if cid is not None and LIO_CHAT_PATTERN.fullmatch(cid) is None:raise InvalidInput('conversation required')
            if before is not None:message_id(before)
        except (ValueError,UnicodeError):return _failure(400)
        try:
            value=await run_in_threadpool(timeline,boundary,resolve_runs,trip_cards,memory_cards,profile_cards,token,cid,before)
        except Exception as error:return _failure(message_failure(request,error,False).status_code)
        return _json(value)

    @app.get('/v4/lio/local-support-action')
    async def local_support_action(request:Request):
        token=_token(request)
        if token is None:return _failure(401)
        try:
            params=_query(request,('conversation_id','message_id'))
            cid=params['conversation_id']
            if LIO_CHAT_PATTERN.fullmatch(cid) is None:raise InvalidInput('conversation required')
            mid=message_id(params['message_id'])
        except (ValueError,UnicodeError):return _failure(400)
        try:
            return await run_in_threadpool(_local_support_action,boundary,resolve_runs,token,cid,mid)
        except Exception as error:
            return _failure(message_failure(request,error,False).status_code)

    @app.get('/v4/lio/trip')
    async def trip_history(request:Request):
        token=_token(request)
        if token is None:return _failure(401)
        try:
            params=_query(request,('conversation_id',),('before',))
            cid=params['conversation_id']
            if not LIO_CHAT_PATTERN.fullmatch(cid):raise InvalidInput('conversation required')
            raw_before=params.get('before')
            before=None
            if raw_before is not None:
                if not re.fullmatch(r'[1-9][0-9]{0,18}',raw_before):raise InvalidInput('invalid history cursor')
                before=int(raw_before)
                if before>=2**63:raise InvalidInput('invalid history cursor')
        except (ValueError,UnicodeError):return _failure(400)
        try:value=await run_in_threadpool(_trip_history,boundary,trip_cards,token,cid,before)
        except TripConflict:return _failure(409)
        except TripDenied:return _failure(403)
        except Exception as error:return _failure(message_failure(request,error,False).status_code)
        return _json(value)
