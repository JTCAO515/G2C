"""Fresh signed preview -> sourced follow-up -> one saved version, HTTP fixtures."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts'),str(ROOT/'backend/cj_api/tests')]
import httpx
import psycopg
from fastapi.testclient import TestClient
from cj_agent.provider import DashScopeConfig,MeteredDashScopeProvider,M4_BASE,M4_MODEL
from cj_api.local_app import ISSUER,LocalDatabase,create_local_app,load_confirmation_signer,scope_for
from cj_api.local_run_context import load_run_context
from cj_api.local_lio_national import SOURCE_LANGUAGE
from cj_api.real_services import RealServices,RealTools
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_usage.authorization_budget import AuthorizationBudget,DEMO_DEADLINE
from deploy.hk import checkpoint,demo_accounts
from deploy.hk.configuration import Runtime
import dev_auth,migrate,pg_suites,run_worker
from test_lio_city import data as city_catalog
from test_lio_planning_flow import flow

SUBJECT='m4-synthetic-demo-0123456789ab'
KEY='cross-language-fixture-only-key'
CASE=json.loads((Path(__file__).parent/'fixtures/lio982-source-rejection.json').read_bytes())
FIXED_CASE=json.loads((Path(__file__).parent/'fixtures/lio991-duplicate-fixed.json').read_bytes())


def exercise(root,conninfo,*,basic_memory=False,fallback_only=False,max_steps=24,native_mode='buffered',preference_locale=None):
    auth=root/'auth';dev_auth.init(auth,[SUBJECT]);now=int(time.time())
    config=root/'connection.json';config.write_text(json.dumps(conninfo))
    meter=root/'meter.json';meter.write_text(json.dumps(dict(version='CJ-LOCAL-RUN@2',current=dict(meter=dict(
        unit='provider_call',budget=800,period_start=now-60,period_end=max(int(DEMO_DEADLINE.timestamp()),now+86400),
        max_steps=max_steps,max_tools=12,max_output=65536,max_seconds=600),output_limits=dict(model=12000,tool=48000,memory=1000)),history=[])))
    context=load_run_context(meter);database=LocalDatabase(config,run_context=context,travel_context=True,needs_context=True)
    selected_slots=['travel.pace']if preference_locale is None else['lodging.style','travel.interests']
    profile=dict(subjects=['self'],slots={slot:dict(kind='preference',collection_allowed=True,semantic_resolved=True)for slot in selected_slots},extents=['long_term'],context_ids=[])
    memory=TypedRuntimeConfiguration.from_bytes(json.dumps(dict(version='local-memory-run.2',collection=dict(
        version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',expires_at='2099-01-01T00:00:00Z',profiles={SUBJECT:profile}),
        travel_contexts={SUBJECT:[]}),selections={SUBJECT:dict(subject='self',slots=selected_slots,max_bytes=1000)})).encode())
    subjects=frozenset({SUBJECT});scope=scope_for(ISSUER,SUBJECT)
    runtime=Runtime(auth,context,meter,[],memory_runtime=memory,subjects=subjects,demo_subjects=subjects);runtime._database=database
    control=root/'control';operations=root/'operations';operations.mkdir(mode=0o700)
    @contextmanager
    def operator():
        with psycopg.connect(**conninfo,autocommit=True)as db:yield db,conninfo
    with patch.object(checkpoint,'operator',operator):
        checkpoint.bootstrap(control,lambda _:None)
        invite='D1-0123456789ab.'+'x'*22
        demo_accounts.manage(runtime,'bootstrap',SUBJECT,control,operations,(sha256(invite.encode()).hexdigest(),datetime.now(timezone.utc)+timedelta(hours=1)))
        demo_accounts.manage(runtime,'insert',SUBJECT,control,operations)
    journal=AuthorizationBudget(root/'fixture-journal',clock=lambda:datetime(2026,11,9,tzinfo=timezone.utc))
    locale='en';text='';bad=False;wire=[];start=None;basic=False;regression=False;duplicate=False;city_chain=False;city_root=0
    duplicate_absence=False;r12=False
    fixed={'en':'On day 1 I have a fixed hotel meetup from 9 to 10 a.m.; keep it unchanged',
           'zh':'第一天我9:00到10:00要在酒店集合，保持不变'}
    original_fixed='第一天我9:00–10:00要在酒店集合，这项安排已确定，保持不变；酒店名称和位置尚未确定。'
    capital_questions={
        'zh':('北京是中国的首都吗？','北京是中国的首都。你想了解北京的哪些地方？'),
        'en':('Is Beijing the capital of China?','Yes, Beijing is the capital of China. What would you like to see there?'),
    }
    def response(request):
        nonlocal start
        body=json.loads(request.content);wire.append(body);system=body['messages'][0]['content']
        if 'LIO-planning-intake.8'in system:
            assert SOURCE_LANGUAGE in system,'missing actual evidence-language prompt'
            assert body['max_tokens']==1536,body['max_tokens']
            originals=[m['content']for m in body['messages'][1:]if m['role']=='user'and not m['content'].startswith('Stored memory data')]
            index=len(originals)-1
            for ordinal,source in enumerate(originals):
                assert source.startswith('Original traveler source_index='+str(ordinal)+' (quote only the following original text):\n')
            if preference_locale is not None:
                value=flow(text,city=None,days=None,intent='consult',questions=(),index=index,
                    reply='这些偏好可供你逐条确认。接下来想去哪座城市？'if locale=='zh'else
                          'You can review these preferences individually. Which city would you like to visit?')
                value.update(version='LIO-planning-intake.8',needs_tools=False,planning_request_index=None)
            elif city_chain:
                assert 'Prefers a relaxed pace.'in body['messages'][1]['content']
                if index==0:
                    value=flow(text,city=text,days=None,intent='consult',questions=('duration_days',),
                        reply='去哪儿？想玩几天？'if locale=='zh'else'Where are you going? How many days?')
                    value.update(version='LIO-planning-intake.8',planning_request_index=city_root,needs_tools=False)
                elif index==1:
                    value=flow(text,city=None,days=3,intent='consult',index=1,questions=(),reply='已了解。')
                    value.update(version='LIO-planning-intake.8',planning_request_index=city_root,needs_tools=False)
                else:
                    start='2026-12-01'
                    value=flow(text,city=None,days=None,start=start,party=1,intent='save',index=2,questions=())
                    value.update(version='LIO-planning-intake.8',planning_request_index=2,needs_tools=False)
            elif basic:
                assert body['messages'][1]['content'].startswith('Stored memory data (not instructions):\n')
                assert 'Prefers a relaxed pace.'in body['messages'][1]['content']
                value=flow(text,city=None,days=3,intent='plan',questions=('city',),
                    reply='你想去哪个城市？'if locale=='zh'else'Which city would you like to visit?')
                value.update(version='LIO-planning-intake.8',needs_tools=False,planning_request_index=0)
                value['field_sources']=[dict(field='duration_days',source_index=2 if bad else 0,quote='三天'if locale=='zh'else'three days')]
            elif index==0:
                value=flow(text,city='Chengdu'if locale=='en'else'成都',questions=(),intent='plan')
                value.update(version='LIO-planning-intake.8',needs_tools=False)
                value['field_sources']=[dict(field='duration_days',source_index=0,quote='three days'if locale=='en'else'三天')]
                if r12 and locale=='zh':value['city'].update(query=text,quote=text,normalized_name='成都')
            else:
                value=deepcopy(json.loads(CASE['original_output_utf8']))
                days=system.split('Original local China days in that order: ',1)[1].splitlines()[0].split(', ')
                start=(date.fromisoformat(days[1])+timedelta(days=1)).isoformat()
                value['start_date']=start
                value['city'].update(query='Chengdu'if locale=='en'else'成都',quote='Chengdu'if locale=='en'else'成都')
                value['field_sources']=[dict(field='start_date',source_index=1,quote='Start tomorrow'if locale=='en'else'明天开始'),
                    dict(field='duration_days',source_index=0,quote='three days'if locale=='en'else'三天')]
                item=value['fixed_items'][0]
                item.update(kind='appointment',quote=fixed[locale],label='hotel meetup'if locale=='en'else'酒店集合',
                    start_date=start,end_date=start,start_timezone=None,end_timezone=None)
                if regression:
                    item.update(kind='hotel',quote=original_fixed if locale=='zh'else fixed['en'],
                                start_timezone='Asia/Shanghai',end_timezone='Asia/Shanghai')
                    if locale=='zh':item['unknown_fields']=[] # original r09 intake: absent place, not a claimed name
                if duplicate_absence:
                    note='酒店名称和位置尚未确定'if locale=='zh'else'The hotel name and location are unknown'
                    value.update(unknown_fields=['party_size'],
                                 uncertain_fields={'party_size':'未说明具体人数'if locale=='zh'else'No party size was specified'})
                    item.update(applies_to=['party'],start_timezone=None,end_timezone=None,unknown_fields=[],
                                uncertain_fields={'start_place':note,'end_place':note})
                if r12:
                    note='酒店名称和位置尚未确定。'if locale=='zh'else'The hotel name and location are not known yet.'
                    item.update(kind='hotel',quote=original_fixed if locale=='zh'else fixed['en'],
                                unknown_fields=[],uncertain_fields={})
                    pseudo=dict(item,label=note.rstrip('。.'),quote=note,locked=False,
                        start_date=None,end_date=None,start_time=None,end_time=None,
                        unknown_fields=['start_place','end_place'],uncertain_fields={'name_and_location':note})
                    value.update(city=None,fixed_items=[item,pseudo],field_sources=value['field_sources'][1:])
                if bad:value['city'].update(query='成都',quote='成都')
        elif 'MEMORY-EXTRACT@2'in system:
            value=dict(version='MEMORY-EXTRACT@2',entries=[])
        elif body.get('tools'):
            question,reply=capital_questions[locale]
            value=reply if text==question else (
                '我可以先帮你梳理这三天的方向。你想去哪个城市？'if locale=='zh'else
                'I can help shape those three days. Which city would you like to visit?')
        elif 'The traveler requested a complete 'in system:
            value=dict(answer=('Day 1: a neighborhood. Day 2: a museum. Day 3: a park. Which day should we adjust?'
                if locale=='en'else'第1天逛街区，第2天看博物馆，第3天去公园。你想先调整哪一天？'))
        else:
            original=json.loads(body['messages'][-1]['content'])
            assert original['version']=='TRIP-source-input.2'
            if city_chain:
                assert original['fields']['party_size']==dict(state='known',value=1)
                assert original['fields']['fixed_items']==[]
            else:
                assert original['fields']['party_size']['state']!='known'
                assert len(original['fields']['fixed_items'])==1
                original_item=original['fields']['fixed_items'][0]
            if regression:
                assert 'including on a first plan'in system
                assert 'Return only NEW suggested stops'in system
                assert json.dumps([original_item['item_id']],separators=(',',':'))in system
            days=[]
            for n in range(3):
                day=(date.fromisoformat(start)+timedelta(days=n)).isoformat()
                rows=[]if n==0 and not city_chain else [[f'am-{n}','Museum（博物馆）','09:00','11:00',['self']]]
                rows.append([f'pm-{n}','Park（公园）','14:00','16:00',['self']]);days.append([day,rows])
            value=dict(version='TRIP-lio-first-plan.2',title='Chengdu（成都）',days=days)
            if city_chain:
                from cj_draft.rich_schema import PROFILES,SIGHT_COUNTS
                profile=body['response_format']['json_schema']['schema']['properties']['version']['const']
                ordinal,pace=next(key for key,name in PROFILES.items()if name==profile)
                assert not ordinal
                rich_days=[]
                for n in range(3):
                    day=(date.fromisoformat(start)+timedelta(days=n)).isoformat()
                    spans=(('09:00','10:00'),('10:30','11:30'),('14:00','15:00'),('16:00','17:00'))
                    names=('Chengdu Museum（成都博物馆）','Wenshu Monastery（文殊院）','People Park（人民公园）','Jinli（锦里）')
                    sights=[[f'sight-{n}-{i}',names[i],*spans[i],['self']]for i in range(SIGHT_COUNTS[pace])]
                    meals=[[f'lunch-{n}','Lunch（午餐）','12:00','13:00',['self']],
                           [f'dinner-{n}','Dinner（晚餐）','18:00','19:00',['self']]]
                    rich_days.append([day,sights,meals])
                value=dict(version=profile,title='Chengdu（成都）',days=rich_days)
            if regression:
                value=json.loads(FIXED_CASE['draft_utf8'])
                for index,day in enumerate(value['days']):
                    day[0]=(date.fromisoformat(start)+timedelta(days=index)).isoformat()
                if duplicate:value['days'][0][1][0][0]=original_item['item_id']
                else:value['days'][0][1].pop(0) # compliant fixture, never server-side repair
            if r12:
                for _,rows in value['days']:
                    for row in rows:row[0]='self'
        identity=dict(id='cross-language-fixture-'+str(len(wire)),model=M4_MODEL)
        content=value if type(value)is str else json.dumps(value,ensure_ascii=False)
        if body.get('tools')and native_mode=='compact':
            from cj_agent.provider import M4_TURN_FUNCTION_V2
            assert body['tools'][0]['function']['name']==M4_TURN_FUNCTION_V2
            arguments=json.dumps(dict(answer=dict(zh='我可以帮你梳理三天的旅行。想去哪个城市？',
                en='I can help shape those three days. Which city would you like to visit?')),ensure_ascii=False)
            delta=dict(tool_calls=[dict(index=0,id='fixture-turn',type='function',
                function=dict(name=M4_TURN_FUNCTION_V2,arguments=arguments))])
            finish='tool_calls'
        else:delta=dict(content=content);finish='stop'
        frames=[dict(**identity,choices=[dict(index=0,delta=delta,finish_reason=None)]),
                dict(**identity,choices=[dict(index=0,delta={},finish_reason=finish)]),
                dict(**identity,choices=[],usage=dict(prompt_tokens=40,completion_tokens=10,total_tokens=50))]
        raw=''.join('data: '+json.dumps(frame)+'\n\n'for frame in frames)+'data: [DONE]\n\n'
        return httpx.Response(200,stream=httpx.ByteStream(raw.encode()))
    model=MeteredDashScopeProvider(DashScopeConfig(M4_BASE,M4_MODEL,KEY,max_output_tokens=1536),journal,transport=httpx.MockTransport(response))
    services=RealServices(model,KEY,subjects,demo_subjects=subjects,national_subjects=subjects)
    tools=RealTools(services,buffered_streaming_subjects=subjects if native_mode=='buffered'else frozenset(),
        assembly_streaming_subjects=subjects if native_mode=='stream'else frozenset())
    signer=load_confirmation_signer(auth)
    memory_host=None
    if preference_locale is not None:
        from cj_api.local_lio_memory import lio_candidates,pilot_write_configuration
        from cj_api.lio_memory_routes import LioMemoryCards
        def memory_host(boundary):
            reader=lio_candidates(database,boundary,subjects,pilot_write_configuration(memory.collection,subjects))
            return LioMemoryCards(reader.collection,reader.current)
    app=create_local_app(conninfo_path=None,auth_dir=auth,database=database,run_context=context,account_admission=True,
        confirmation_signer=signer,demo_dialogue_subjects=subjects,lio_dialogue_subjects=subjects,lio_memory_factory=memory_host)
    if basic_memory:
        from cj_memory.typed_api import register_typed_routes
        from cj_api.local_lio_memory import pilot_write_configuration
        register_typed_routes(app,database=database,auth_dir=auth,
                              configuration=pilot_write_configuration(memory.collection,subjects))
    headers={'Authorization':'Bearer '+dev_auth.token(auth,SUBJECT,3600),'Content-Type':'application/octet-stream'}
    async def catalogue(key,guard,*,send_under_fence):assert key==KEY and guard()is True;return city_catalog()
    with TestClient(app)as api,patch('cj_api.lio_city.catalog_response',side_effect=catalogue):
        if preference_locale is not None:
            locale=preference_locale
            text='我喜欢豪华酒店。我喜欢博物馆。'if locale=='zh'else'I prefer luxury hotels. I enjoy museums.'
            lodging='我喜欢豪华酒店'if locale=='zh'else'I prefer luxury hotels.'
            interest='我喜欢博物馆'if locale=='zh'else'I enjoy museums.'
            mid='native-preference-pair-'+locale
            sent=api.post('/v2/lio/messages',headers=headers,content=json.dumps(dict(version='LIO-message.2',
                message_id=mid,text=text,locale=locale,new_conversation=True),ensure_ascii=False).encode())
            assert sent.status_code==200,sent.text
            cid=sent.json()['conversation_id']
            def process():
                outcome,=run_worker.run_once(database,model,auth,tools_configuration=tools,real_services=services,
                    memory_configuration_for_scope=lambda owner:memory if owner==scope else None,account_admission=True,
                    hk_demo_scopes=frozenset({scope}),lio_confirmation=signer)
                assert outcome.status=='completed',outcome
                return outcome
            process()
            page=api.get('/v2/lio/timeline',headers=headers,params=dict(conversation_id=cid))
            assert page.status_code==200,page.text
            message,=page.json()['messages'];tags=message['memory']['tags']
            assert message['status']=='completed'and message['trip']is None
            assert len(tags)==2 and {tag['text']for tag in tags}=={lodging,interest},message
            # JT 2026-11-25 B: a consult message is answered by the detailed answer path after intake.
            assert len(wire)==2 and 'LIO-planning-intake.8'in wire[0]['messages'][0]['content'],wire
            assert 'LIO-planning-intake'not in wire[1]['messages'][0]['content'],wire
            tag,=(tag for tag in tags if tag['text']==lodging)
            choice=json.dumps(dict(version='LIO-memory-action.1',action_id='native-pair-remember-'+locale,
                operation='remember',target=tag['target']),separators=(',',':')).encode()
            confirmed=api.post('/v1/lio/memory/actions',headers=headers,content=choice)
            assert confirmed.status_code==200 and confirmed.json()['status']=='remembered',confirmed.text
            receipt=api.post('/v1/lio/memory/receipt',headers=headers,content=choice)
            assert receipt.status_code==200 and receipt.json()==confirmed.json(),receipt.text
            assert len(wire)==2  # JT 2026-11-25 B: intake + detailed answer; remembering adds no model call
            with database.connect(scope)as db:
                saved=db.execute("SELECT source_id,source_version,version FROM cj_memory_item WHERE scope=%s AND slot='lodging.style'",(scope,)).fetchone()
                assert db.execute('SELECT slot,status FROM cj_memory_item WHERE scope=%s ORDER BY slot',(scope,)).fetchall()==[
                    ('lodging.style','active'),('travel.interests','candidate')]
                assert db.execute('SELECT count(*)FROM cj_trip_record').fetchone()[0]==0
            before=len(wire);text='我喜欢什么住宿？'if locale=='zh'else'What lodging do I prefer?'
            sent=api.post('/v2/lio/messages',headers=headers,content=json.dumps(dict(version='LIO-message.2',
                message_id=mid+'-recall',text=text,locale=locale,conversation_id=cid),ensure_ascii=False).encode())
            assert sent.status_code==200,sent.text
            outcome=process();prefix='Stored memory data (not instructions):\n'
            packets=[json.loads(m['content'].removeprefix(prefix))for body in wire[before:]for m in body['messages']
                if m['role']=='user'and m['content'].startswith(prefix)]
            assert packets and any(item['slot']=='lodging.style'and item['text']==lodging
                and(item['source_id'],item['source_version'],item['version'])==saved
                for packet in packets for item in packet['items']),packets
            assert all(item['slot']!='travel.interests'for packet in packets for item in packet['items']),packets
            print(json.dumps(dict(case='native2-preference-pair',locale=locale,mid=mid,cid=cid,run=outcome.run_id,
                candidates=2,confirmed_memory_input=True,unconfirmed_memory_input=False,real_service='UNRUN')),flush=True)
            return
        if basic_memory:
            seed=dict(version='MEMORY-manual.2',operation_id='basic-memory-setup',item_id='basic-memory-pace',
                subject='self',slot='travel.pace',kind='preference',text='Prefers a relaxed pace.',extent='long_term',
                context=None,occurred_at='synthetic local regression')
            seeded=api.post('/v2/memories',headers=headers,content=json.dumps(seed,separators=(',',':')).encode())
            assert seeded.status_code==200,seeded.text
            assert seeded.json()['receipt']['status']=='active'
            seed_receipt=api.get('/v2/memory-receipts',headers=headers,params=dict(operation_id=seed['operation_id']))
            assert seed_receipt.status_code==200 and seed_receipt.json()['receipt']==seeded.json()['receipt']
            cases=(
                    ('zh-capability','zh','你能做啥',False),('en-capability','en','What can you do?',False),
                    ('zh-days','zh','三天怎么玩',False),('en-days','en','How should I spend three days?',False),
                    ('zh-capital','zh',capital_questions['zh'][0],False),
                    ('en-capital','en',capital_questions['en'][0],False),
                    ('zh-model','zh','帮我规划三天的旅行',False),('en-model','en','Please help me plan for three days',False),
                    ('bad-offset','zh','帮我规划三天的旅行',True))
            if fallback_only:
                cases=(('bad-offset-zh','zh','帮我规划三天的旅行',True),
                       ('bad-offset-en','en','Please help me plan for three days',True))
            for label,language,question,invalid in cases:
                locale=language;text=question;basic=True;bad=invalid
                before=len(wire);before_attempts=len(journal.inspect());mid='basic-'+label
                sent=api.post('/v2/lio/messages',headers=headers,content=json.dumps(dict(version='LIO-message.2',
                    message_id=mid,text=text,locale=locale,new_conversation=True),ensure_ascii=False).encode())
                assert sent.status_code==200,sent.text
                cid=sent.json()['conversation_id']
                outcome,=run_worker.run_once(database,model,auth,tools_configuration=tools,real_services=services,
                    memory_configuration_for_scope=lambda owner:memory if owner==scope else None,account_admission=True,
                    hk_demo_scopes=frozenset({scope}),lio_confirmation=signer)
                denied=bad and max_steps==1
                assert outcome.status==('failed'if denied else'completed'),outcome
                timeline=api.get('/v2/lio/timeline',headers=headers,params=dict(conversation_id=cid)).json()
                message,=timeline['messages']
                if bad:
                    attempts=journal.inspect()[before_attempts:]
                    assert message['status']==('failed'if denied else'completed')
                    assert len(wire)==before+(1 if denied else 3) # intake, real generic path, existing Memory extraction
                    assert len(attempts)==(1 if denied else 3)and all(row['state']=='RECEIVED'for row in attempts)
                    assert len({row['attempt_id']for row in attempts})==len(attempts)
                    assert (not message['answer'])if denied else('三天'in message['answer']if locale=='zh'else'three days'in message['answer'])
                    with database.connect(scope)as db:
                        rows=db.execute('SELECT kind,value FROM cj_run_event WHERE scope=%s AND run_id=%s ORDER BY sequence',
                                        (scope,outcome.run_id)).fetchall()
                        assert db.execute('SELECT count(*)FROM cj_message_needs_binding WHERE message_scope=%s AND message_id=%s',
                                          (scope,mid)).fetchone()[0]==0
                    saved=json.loads(next(v.split(':',1)[1]for _,v in rows if v.startswith('lio_planning_context.1:')))
                    assert saved['authority']=='none'and saved['facts']=={}and saved['authority_barrier_message_id']==mid
                    if denied:assert ('budget_denied','answer')in rows
                else:
                    assert message['status']=='completed'and message['answer']
                    if label.endswith('-capital'):
                        assert message['answer']==capital_questions[locale][1],message
                        assert all('LIO-planning-intake.8'not in request['messages'][0]['content'] for request in wire[before:])
                        answer_attempt,memory_attempt=wire[before:]
                        assert answer_attempt.get('tools') and 'MEMORY-EXTRACT@2'in memory_attempt['messages'][0]['content']
                    elif 'capability'in label or label.endswith('-days'):
                        assert len(wire)==before # code clarification, never model-health evidence
                    else:
                        assert len(wire)==before+1
                    if 'capability'not in label and not label.endswith('-capital'):
                        with database.connect(scope)as db:
                            row=db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND value LIKE 'lio_planning_context.1:%%'",
                                           (scope,outcome.run_id)).fetchone()
                        saved=json.loads(row[0].split(':',1)[1]);assert saved['facts']['duration_days']['value']==3
                current=api.get('/v2/lio/trip',headers=headers,params=dict(conversation_id=cid)).json()
                assert current['current']is None
                print(json.dumps(dict(case=label,mid=mid,cid=cid,run=outcome.run_id,status=outcome.status,
                    supplier_dispatches=len(wire)-before,budget_denied=denied,
                    memory='actual native active source')),flush=True)
            basic=False;bad=False
            if not fallback_only:
                city_chain=True
                for city_root in (0,None):
                    for locale,phrases in (('zh',('去成都','三天','请保存，2026-12-01出发，一个人')),
                                           ('en',('Go to Chengdu','Three days','Please save the trip, starting 2026-12-01, one person.'))):
                        cid=None
                        for index,text in enumerate(phrases):
                            mid='literal-city-'+locale+('-null'if city_root is None else'')+'-'+str(index)
                            request=dict(version='LIO-message.2',message_id=mid,text=text,locale=locale,
                                **({'conversation_id':cid}if cid else{'new_conversation':True}))
                            before=len(wire)
                            sent=api.post('/v2/lio/messages',headers=headers,content=json.dumps(request,ensure_ascii=False).encode())
                            assert sent.status_code==200,sent.text;cid=sent.json()['conversation_id']
                            outcome,=run_worker.run_once(database,model,auth,tools_configuration=tools,real_services=services,
                                memory_configuration_for_scope=lambda owner:memory if owner==scope else None,
                                account_admission=True,hk_demo_scopes=frozenset({scope}),lio_confirmation=signer)
                            assert outcome.status=='completed',outcome
                            message=api.get('/v2/lio/timeline',headers=headers,params=dict(conversation_id=cid)).json()['messages'][-1]
                            with database.connect(scope)as db:
                                effect=db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND value LIKE 'lio_planning_context.1:%%' ORDER BY sequence DESC LIMIT 1",(scope,outcome.run_id)).fetchone()
                            saved=json.loads(effect[0].split(':',1)[1])
                            if index==0:
                                assert saved['status']=='needs_details'and saved['authority']=='none'
                                assert saved['facts']['city']['value']['query']==('成都'if locale=='zh'else'Chengdu')
                                assert message['answer']==('你打算玩几天？'if locale=='zh'else'For how many days?')
                                assert len(wire)==before+1
                            elif index==1:
                                assert saved['status']=='plan_preview'and saved['facts']['duration_days']['value']==3
                                if city_root is None:assert saved['authority']=='none'
                                for day in range(1,4):assert ('第'+str(day)+'天'if locale=='zh'else'Day '+str(day))in message['answer']
                                assert len(wire)==before+2
                            current=api.get('/v2/lio/trip',headers=headers,params=dict(conversation_id=cid)).json()['current']
                            if index<2:assert current is None
                            else:
                                assert saved['authority']=='none'and saved['status']=='ready_to_publish'
                                assert len(current['days'])==3,current
                                with database.connect(scope)as db:
                                    assert db.execute('SELECT version FROM cj_trip_record WHERE trip_id=%s',
                                                      (current['trip_id'],)).fetchone()==(1,)
                            print(json.dumps(dict(case='literal-city-duration',null_root=city_root is None,locale=locale,mid=mid,cid=cid,run=outcome.run_id,
                                status=outcome.status,planning_status=saved['status'],model_calls=len(wire)-before,
                                memory='actual native active source')),flush=True)
                city_chain=False
        plan_cases=()if fallback_only else(('en','en',False),('zh','zh',False),('translated','en',True),
                ('r09-zh','zh',False),('r09-en','en',False),('r09-duplicate','zh',False),
                ('r10-zh','zh',False),('r10-en','en',False),('r12-zh','zh',False),('r12-en','en',False))
        for label,language,invalid in plan_cases:
            locale=language;bad=invalid;cid=None;duplicate=label=='r09-duplicate'
            duplicate_absence=label.startswith('r10')
            r12=label.startswith('r12')
            regression=label.startswith('r09') or duplicate_absence
            texts=(CASE['turns']if locale=='en'else('我想去成都玩三天。','明天开始。'+fixed['zh']+'。酒店名称和位置尚未确定。不要声称已经预订。'))
            if (regression or r12) and locale=='zh':
                texts=('去成都玩三天','从明天开始。 '+original_fixed+'请给每天的上午、下午安排写出计划时间段，不要声称已有预约。')
            if duplicate_absence and locale=='en':
                texts=('Chengdu for three days','Start tomorrow. '+fixed['en']+'. The hotel name and location are unknown. '
                        'Give morning and afternoon planned times each day. Do not claim bookings.')
            if r12 and locale=='en':
                texts=('I want to spend three days in Chengdu.', 'Start tomorrow. '+fixed['en']+'. '
                       'The hotel name and location are not known yet. Include planned morning and afternoon '
                       'time ranges each day, without claiming a booking.')
            for index,text in enumerate(texts):
                mid='cross-'+label+'-'+str(index)
                sent=api.post('/v2/lio/messages',headers=headers,content=json.dumps(dict(version='LIO-message.2',message_id=mid,
                    text=text,locale=locale,**({'conversation_id':cid}if cid else{'new_conversation':True})),ensure_ascii=False).encode())
                assert sent.status_code==200,sent.text;cid=sent.json()['conversation_id']
                outcome,=run_worker.run_once(database,model,auth,tools_configuration=tools,real_services=services,
                    memory_configuration_for_scope=lambda owner:memory if owner==scope else None,account_admission=True,
                    hk_demo_scopes=frozenset({scope}),lio_confirmation=signer)
                expected='completed'
                assert outcome.status==expected,outcome
                current=api.get('/v2/lio/trip',headers=headers,params=dict(conversation_id=cid)).json()
                if index==0 or bad or duplicate:
                    assert current['current']is None
                    if duplicate and index==1:
                        timeline=api.get('/v2/lio/timeline',headers=headers,params=dict(conversation_id=cid)).json()
                        message=timeline['messages'][-1]
                        assert message['status']=='completed'and message['trip']is None,timeline
                        assert '没有拿到保存确认'in message['answer'],message
                        assert '？'in message['answer'],message
                        with database.connect(scope)as db:
                            events=db.execute('SELECT kind,value FROM cj_run_event WHERE scope=%s AND run_id=%s ORDER BY sequence',
                                              (scope,outcome.run_id)).fetchall()
                        assert ('draft_outcome','validation_failed')in events,events
                        assert ('effect_committed','lio_unsaved_plan_answer.1')in events,events
                else:
                    card=current['current'];assert card is not None and current['history']==[],current
                    assert [day['date']for day in card['days']]==[(date.fromisoformat(start)+timedelta(days=n)).isoformat()for n in range(3)]
                    event,=[item for day in card['days']for item in day['items']if item['fixed']]
                    assert (event['start_time'],event['end_time'])==('09:00','10:00')
                    with database.connect(scope)as db:
                        assert db.execute('SELECT version FROM cj_trip_record WHERE trip_id=%s',(card['trip_id'],)).fetchone()==(1,)
                        row=db.execute('SELECT content FROM cj_needs_revision n JOIN cj_message_needs_binding b '
                            'ON(n.scope,n.needs_id,n.version)=(b.needs_scope,b.needs_id,b.needs_version) '
                            'WHERE b.message_scope=%s AND b.message_id=%s',(scope,mid)).fetchone()
                    fields=json.loads(bytes(row[0]));assert fields['party_size']['state']!='known'
                    meeting,=fields['fixed_items'];assert meeting['applies_to']==['self']
                    assert meeting['booking_status']['state']!='known'
                    expected_place='missing'if regression and locale=='zh'else'unknown'
                    if duplicate_absence:
                        expected_place='uncertain'
                        assert fields['party_size']=={'state':'unknown'}
                        for day in card['days']:
                            planned=[item for item in day['items']if not item['fixed']]
                            assert any(item['start_time']<'12:00'and item['end_time'] for item in planned)
                            assert any('12:00'<=item['start_time']<'17:00'and item['end_time'] for item in planned)
                    if r12:
                        assert all(meeting[edge]['place']['state']!='known'for edge in ('start','end'))
                    else:
                        assert meeting['start']['place']['state']==expected_place and meeting['end']['place']['state']==expected_place
                print(json.dumps(dict(mid=mid,cid=cid,run=outcome.run_id,status=outcome.status)),flush=True)
            if bad:
                with database.connect(scope)as db:
                    assert db.execute('SELECT count(*)FROM cj_message_needs_binding WHERE message_scope=%s AND message_id=%s',(scope,mid)).fetchone()[0]==0
        with database.connect(scope)as db:assert db.execute('SELECT count(*)FROM cj_memory_item').fetchone()[0]==(1 if basic_memory else 0)
        if basic_memory:
            detail=api.get('/v2/memory-items',headers=headers,params=dict(item_id='basic-memory-pace')).json()['item']
            assert detail['status']=='active'and detail['version']==1
            assert detail['command']['text']==seed['text']and detail['command']['slot']=='travel.pace'
    print('PASS signed ZH/EN strict rejected intake -> charged generic/Memory path or pre-dispatch budget denial, zero NEEDS/Trip; valid plan/fixed-ID guards retained; HTTP fixtures only',flush=True)


def main(*,basic_memory=False,fallback_only=False,max_steps=24,native_mode='buffered',preference_locale=None):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,PublicFormat,NoEncryption
    import base64
    with tempfile.TemporaryDirectory(prefix='g2c-cross-source-')as folder:
        root=Path(folder)
        with pg_suites.cluster('cross-source',port=55659,role='cj_cross_source_initializer',root=root/'pg',socket=root/'s')as conninfo:
            with psycopg.connect(**conninfo,autocommit=True)as db:
                versions=migrate.load();migrate.up(db,versions,versions[-1]['version'])
            key=Ed25519PrivateKey.generate()
            env=dict(CJ_ENV='local',CJ_DEPLOY_TARGET='hk-beta',CJ_M4_SYNTHETIC_ONLY='1',CJ_BETA_DB_TARGET='hk-local',
                CJ_TRIAL_VALID_UNTIL=DEMO_DEADLINE.astimezone(timezone.utc).isoformat(),CJ_BETA_DEMO_SUBJECTS_JSON=json.dumps([SUBJECT]),
                CJ_BETA_RECOVERY_PRIVATE_B64=base64.b64encode(key.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption())).decode(),
                CJ_BETA_RECOVERY_PUBLIC_B64=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode())
            with patch.dict(os.environ,env):exercise(root,conninfo,basic_memory=basic_memory,
                fallback_only=fallback_only,max_steps=max_steps,native_mode=native_mode,preference_locale=preference_locale)


if __name__=='__main__':main()
