"""#3031 actual signed MEMORY-ERASURE composition 2 + actual B/C hooks + restricted PG.

A memory erasure that completed stays complete when the registry later changes:
re-POSTing the same original command and reading progress return
online_status=complete, the operation is never latched blocked and its rows
(including the row version) are not rewritten. An operation already latched by
the pre-#3031 audit reads complete without being unlatched or rewritten.
"""
import json,os,sys,tempfile,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
import psycopg
from fastapi.testclient import TestClient

root_repo=Path(__file__).resolve().parents[3];sys.path[:0]=[str(root_repo/'scripts'),str(root_repo/'backend/memory_withdrawal/tests')]
import dev_auth,local_run_context
from cj_api.local_run_context import load_run_context
from cj_api.local_cleanup import Configuration
from cj_memory.manual import ManualPolicy
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_memory.typed_api import create_local_typed_app
from cj_memory_jobs.extraction import CollectionPolicy
from cj_memory_withdrawal.erasure_app import create_erasure_app_v2
from cj_memory_withdrawal.erasure_service import ORDER
from cj_cleanup.core import encode
from cj_cleanup.memory_payloads import hooks,hold_payloads
from memory_test_inventory import write_inventory


def exercise(root,path):
    who='complete-drift';auth=root/'auth';dev_auth.init(auth,[who]);now=int(time.time())
    quota=root/'quota.json';quota.write_bytes(encode(dict(version='CJ-LOCAL-RUN@2',history=[],current=dict(
        meter=dict(unit='provider_call',budget=20,period_start=now-60,period_end=now+3600,max_steps=5,max_tools=5,max_output=20000,max_seconds=600),
        output_limits=dict(model=4000,tool=4000,memory=4000)))))
    run=load_run_context(quota);local_run_context.provision_budget(path,run,who)
    headers={'Authorization':'Bearer '+dev_auth.token(auth,who,30),'Content-Type':'application/octet-stream'}
    deadline=datetime.now(timezone.utc)+timedelta(hours=1)
    extraction=CollectionPolicy(frozenset({'self'}),frozenset({'diet.spicy'}),5,4096,lambda entry:True,lambda entry,rows:all(entry.text==row.text for row in rows))
    memory=ManualPolicy(extraction.subjects,extraction.slots,frozenset({'long_term'}),frozenset(),deadline,lambda c,r:True,lambda c,r:True)
    resolve=lambda p:(extraction,memory,lambda e:(None,None))
    profile=dict(subjects=['self'],slots={'diet.spicy':dict(kind='preference',collection_allowed=True,semantic_resolved=True)},extents=['long_term'],context_ids=[])
    collection=dict(version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',expires_at=deadline.isoformat(),profiles={who:profile}),travel_contexts={who:[]})
    runtime=TypedRuntimeConfiguration.from_bytes(encode(dict(version='local-memory-run.2',collection=collection,selections={who:dict(subject='self',slots=['diet.spicy'],max_bytes=8000)})))
    def ok(response):
        assert response.status_code==200,response.text
        return response.json()
    with TestClient(create_local_typed_app(conninfo_path=path,auth_dir=auth,configuration=runtime.collection)) as manager:
        ok(manager.post('/v2/memories',content=encode(dict(version='MEMORY-manual.2',operation_id='explicit-save',item_id='explicit-item',subject='self',
            slot='diet.spicy',kind='preference',text='No spicy food',extent='long_term',context=None,occurred_at='date unknown')),headers=headers))
    registry=root/'registry.json';write_inventory(registry,'complete-drift-memory');original=registry.read_bytes()
    described=json.loads(original);described['stores'][0]['sensitive_fields']='changed description'
    added=json.loads(original);added['stores'].append(dict(id='later-store',cleanup_hook='UNIMPLEMENTED'))
    drifts=(encode(described),encode(added),original+b'\n')
    config=Configuration({'local':b'complete-drift-synthetic-only-key'},'local',3600,ORDER,registry)
    erasure=create_erasure_app_v2(conninfo_path=path,auth_dir=auth,run_context=run,resolve_collection=resolve,
        cleanup_configuration=config,resolve_backend_hooks=hooks,hold_payloads=hold_payloads)
    raw=encode(dict(version='MEMORY-ERASURE@1',action_id='delete-explicit',item_id='explicit-item',expected_version=1,derived_range='owned_trip_derived_scope'))
    conninfo=json.loads(path.read_text())
    def state(operation):
        with psycopg.connect(**conninfo) as conn:
            root_row=conn.execute('SELECT xmin::text,blocked,purpose,t::text FROM cj_cleanup_operation t WHERE operation_id=%s',(operation,)).fetchone()
            steps=conn.execute('SELECT xmin::text,t::text FROM cj_cleanup_step t WHERE operation_id=%s ORDER BY target',(operation,)).fetchall()
            results=conn.execute('SELECT t::text FROM cj_cleanup_domain_result t WHERE operation_id=%s ORDER BY invocation_id',(operation,)).fetchall()
        return root_row,steps,results
    with TestClient(erasure) as client:
        def submit():
            return ok(client.post('/v1/memory-erasures',content=raw,headers=headers))['result']
        def progress():
            return ok(client.get('/v1/memory-erasure-progress',params={'action_id':'delete-explicit'},headers=headers))['result']
        deleted=submit();op=deleted['operation_id']
        assert deleted['online_status']=='complete',deleted
        before=state(op)
        assert before[0][1:3]==(False,'memory') and len(before[1])==len(ORDER)
        for value in drifts:
            registry.write_bytes(value)
            again=submit()
            assert again['operation_id']==op and again['online_status']=='complete',again
            assert all(s['state']=='confirmed' for s in again['steps'])
            assert progress()['online_status']=='complete'
            assert state(op)==before
        print('PASS completed memory erasure, registry drift (description/new store/whitespace), same original POST again: complete, blocked=false, rows and row version unchanged')
        with psycopg.connect(**conninfo) as conn:
            conn.execute('UPDATE cj_cleanup_operation SET blocked=true WHERE operation_id=%s',(op,))
        latched=state(op)
        assert latched[0][1] is True
        for value in (original,drifts[0]):
            registry.write_bytes(value)
            assert submit()['online_status']=='complete'
            assert progress()['online_status']=='complete'
            assert state(op)==latched
        print('PASS already latched completed memory erasure: POST/progress read complete, blocked stays true, nothing rewritten')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='erasure-complete-drift-') as folder:
        exercise(Path(folder),Path(os.environ['CJ_E2E_CONNINFO']))
