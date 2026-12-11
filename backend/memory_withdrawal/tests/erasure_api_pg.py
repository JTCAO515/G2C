"""Candidate signed deletion API reports real UNKNOWN without fake B cleanup."""
import json,os,sys,tempfile
from hashlib import sha256
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import psycopg
from fastapi.testclient import TestClient
from cj_api.local_cleanup import Configuration
from cj_cleanup.store import receipt_for
from cj_memory_withdrawal.erasure_app import create_erasure_app,create_erasure_app_v2
from cj_memory_withdrawal.erasure_command import VERSION
from cj_memory_withdrawal.erasure_service import ORDER
from cj_cleanup.core import encode
from cj_cleanup.core import Denied
from cj_memory_withdrawal.erasure_evidence import compare_prepared
from source_graph_pg import exercise as seed

ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'scripts'))
import migrate,pg_suites


_TRACE_INSERT=('INSERT INTO cj_lio_turn_trace(scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,input,meta,redaction) '
               "VALUES(%s,%s,'chat-2731','msg-2731','old','note','harness.turn','ok',now(),'{\"text\":\"very slow pace\"}','{}','lio-trace-redact.1')")


def _seed_trace(path,scope):
    """#2731: two trace rows on the deleting account's own RUN, one on another account's RUN (owner inserts)."""
    other='local:trace-2731:other'
    with psycopg.connect(**json.loads(path.read_text())) as conn:
        own=conn.execute('SELECT run_id FROM cj_message_receipt WHERE scope=%s ORDER BY run_id LIMIT 1',(scope,)).fetchone()
        assert own is not None,'fixture lacks a RUN receipt for the deleting account'
        conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s)',(other,))
        conn.execute("INSERT INTO cj_message_chat(scope,conversation_id,generation,epoch,active) VALUES(%s,'chat-2731','g',0,true)",(other,))
        conn.execute('INSERT INTO cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,input_sha256,raw_input) '
                     "VALUES(%s,'msg-2731','chat-2731','g',1,'run-2731',%s,%s)",(other,'0'*64,b'{}'))
        for _ in range(2):conn.execute(_TRACE_INSERT,(scope,own[0]))
        conn.execute(_TRACE_INSERT,(other,'run-2731'))
    assert _trace_counts(path,scope,other)==(2,1)
    return other


def _trace_counts(path,scope,other):
    """Rows still holding content per account; a cleared row stays as a blank shell (0069: the runtime holds no DELETE)."""
    with psycopg.connect(**json.loads(path.read_text())) as conn:
        assert conn.execute("SELECT count(*) FROM cj_lio_turn_trace WHERE erased_at IS NOT NULL AND NOT (input='{}' AND output IS NULL AND meta='{}')").fetchone()==(0,)
        return tuple(conn.execute('SELECT count(*) FROM cj_lio_turn_trace WHERE scope=%s AND erased_at IS NULL',(s,)).fetchone()[0] for s in (scope,other))


def exercise(root,path,*,composition=1):
    f=seed(root,path);registry=root/'registry.json'
    stores=[dict(id='memory-derived',cleanup_protocol='CLEANUP@1.1'),
        dict(id='checkpoints',objects=[dict(id='run',cleanup_protocol='CLEANUP@1.1')]),
        dict(id='business',objects=[dict(id=t.split('/')[1],cleanup_protocol='CLEANUP@1.1') for t in ORDER if t.startswith('business/')])]
    registry.write_bytes(encode(dict(version='erasure-api-observation-component',stores=stores)))
    config=Configuration({'local':b'candidate-erasure-api-component-key'},'local',3600,ORDER,registry)
    observed=[]
    class Unknown:
        def __init__(self,reader):self.reader=reader
        def execute(self,request):
            proof=json.loads(self.reader.read_evidence(request));job=proof['jobs'][0]
            assert compare_prepared(job,f['prepared'])==sha256(f['prepared']).hexdigest()
            assert sha256(job['original_utf8'].encode()).hexdigest()==job['original_input_sha256']
            assert job['publication_utf8'] is None  # Explicit legacy Collection completion, not Pub2/3.
            assert job['model_output_sha256'] is not None
            envelope=json.loads(f['prepared']);data=json.loads(envelope['messages'][0]['content']);data['messages'][0]['text']='unrelated bytes'
            envelope['messages'][0]['content']=json.dumps(data)
            try:compare_prepared(job,encode(envelope))
            except Denied:pass
            else:raise AssertionError('frozen source proof accepted unrelated prepared text')
            observed.append(('execute',request.target));return receipt_for(request,'unknown')
        def reconcile(self,request):observed.append(('reconcile',request.target));return receipt_for(request,'unknown')
    state=dict(ready=False,preflight=0)
    def backend(store,scope,reader):
        state['reader']=reader
        return {target:Unknown(reader) for target in ('business/message','checkpoints/run','business/usage')}
    @contextmanager
    def hold_payloads(store,scope,association,prototype):
        assert json.loads(association)['operation_id']==prototype.operation_id
        assert store.query(prototype.operation_id)['status']=='in_progress'
        assert observed==[]
        try:state['reader'].read_original(prototype)
        except Denied:pass
        else:raise AssertionError('pending preflight granted a physical erasure intent')
        state['preflight']+=1
        yield state['ready']
    options=dict(conninfo_path=path,auth_dir=f['auth'],resolve_collection=lambda principal:None,
                 cleanup_configuration=config,resolve_backend_hooks=backend)
    app=create_erasure_app_v2(**options,hold_payloads=hold_payloads) if composition==2 else create_erasure_app(**options)
    raw=encode(dict(version=VERSION,action_id='delete-action',item_id=f['item_id'],expected_version=3,derived_range='owned_trip_derived_scope'))
    other=_seed_trace(path,f['scope'])
    with TestClient(app) as client:
        if composition==2:
            busy=client.post('/v1/memory-erasures',content=raw,headers=f['headers']['graph-alice'])
            assert busy.status_code==200,busy.text
            pending=busy.json()['result'];assert pending['online_status']=='in_progress'
            assert observed==[] and all(s['state']=='pending' for s in pending['steps'])
            assert _trace_counts(path,f['scope'],other)==(0,1)  # #2731: the busy POST already froze, so already erased
            state['ready']=True
        response=client.post('/v1/memory-erasures',content=raw,headers=f['headers']['graph-alice'])
        assert response.status_code==200,response.text
        result=response.json()['result'];assert result['stop_use']=='stopped' and result['online_status']=='unknown'
        assert _trace_counts(path,f['scope'],other)==(0,1)  # #2731: the freeze cleared this account's trace only
        assert observed==[('execute','business/message')]
        response=client.get('/v1/memory-erasure-progress',params={'action_id':'delete-action'},headers=f['headers']['graph-alice'])
        assert response.status_code==200 and response.json()['result']['online_status']=='unknown',response.text
        response=client.post('/v1/memory-erasures',content=raw,headers=f['headers']['graph-alice'])
        assert response.status_code==200 and response.json()['result']['online_status']=='unknown',response.text
        assert observed.count(('execute','business/message'))==1
        assert ('reconcile','business/message') in observed
        if composition==2:assert state['preflight']==2
        response=client.post('/v1/memory-erasures',content=raw+b' ',headers=f['headers']['graph-alice'])
        assert response.status_code==409,response.text
        foreign=client.get('/v1/memory-erasure-progress',params={'action_id':'delete-action'},headers=f['headers']['graph-bob'])
        assert foreign.status_code!=200 and 'result' not in foreign.json(),foreign.text
        invited=f['auth']/'invited.json';before=invited.read_bytes();dumps=json.dumps;revoked=[]
        def encode_response(value,*args,**kwargs):
            if type(value) is dict and value.get('version')=='MEMORY-ERASURE-response@1' and not revoked:
                invited.write_text(dumps([name for name in json.loads(before) if name!='graph-alice']));revoked.append(True)
            return dumps(value,*args,**kwargs)
        try:
            with patch.object(json,'dumps',encode_response):
                denied=client.get('/v1/memory-erasure-progress',params={'action_id':'delete-action'},headers=f['headers']['graph-alice'])
            assert revoked==[True] and denied.status_code==403 and 'result' not in denied.json(),denied.text
        finally:invited.write_bytes(before)
    with psycopg.connect(**json.loads(path.read_text())) as conn:
        assert conn.execute('SELECT status FROM cj_memory_item WHERE scope=%s AND item_id=%s',(f['scope'],f['item_id'])).fetchone()==('withdrawn',)
        assert conn.execute('SELECT count(*) FROM cj_memory_erasure_manifest WHERE scope=%s',(f['scope'],)).fetchone()==(1,)
    assert _trace_counts(path,f['scope'],other)==(0,1)  # repeated POSTs reconcile; nothing re-runs or resurrects
    print('PASS #2731 deleting a memory clears the content of the account\'s Lio trace rows in the freeze transaction; another account keeps its content')
    print('PASS candidate signed API freezes exact selected item, stops use, reports genuine UNKNOWN with no fake B erasure; read/repeated POST reconcile original without redispatch, byte alias conflicts, other owner/final-encode withdrawal deny. Backend test hooks observation-only, complete deletion UNRUN')


if __name__=='__main__':
    with patch.dict(os.environ,{'CJ_ENV':'local'}),tempfile.TemporaryDirectory(prefix='c-erasure-api-') as folder:
        root=Path(folder)
        if os.environ.get('CJ_E2E_CONNINFO'):
            exercise(root,Path(os.environ['CJ_E2E_CONNINFO']))
            from erasure_stop_context_pg import exercise as actual_context
            context_root=root/'actual-worker-context';context_root.mkdir()
            actual_context(context_root,Path(os.environ['CJ_E2E_CONNINFO']))
            import subprocess
            cases=(('erasure_stop_context_pg.py',['--complete'],55842),('erasure_shared_decision_pg.py',[],55843),
                   ('manual_history_erasure_pg.py',[],55852),('manual_history_erasure_pg.py',['--phase','pending'],55855),
                   ('manual_history_erasure_pg.py',['--phase','prepared'],55853),('manual_history_erasure_pg.py',['--phase','unknown'],55854),
                   ('manual_history_erasure_pg.py',['--long-id'],55856),('manual_history_erasure_pg.py',['--empty-history'],55858),
                   ('erasure_stop_context_pg.py',['--complete','--hong-kong-envelopes','history'],55859),
                   ('erasure_stop_context_pg.py',['--complete','--hong-kong-envelopes','intake'],55863),
                   ('erasure_stop_context_pg.py',['--complete','--hong-kong-envelopes','trip'],55864))
            for script,args,port in cases:
                with tempfile.TemporaryDirectory(prefix='actual-erasure-suite-') as folder:
                    case_root=Path(folder)
                    with pg_suites.cluster('actual_erasure_'+str(port),port=port,role='cj_actual_erasure_'+str(port),
                                          root=case_root/'pg',socket=case_root/'s') as config:
                        with psycopg.connect(**config,autocommit=True) as conn:
                            chain=migrate.load();migrate.up(conn,chain,chain[-1]['version'])
                        path=case_root/'conninfo.json';path.write_text(json.dumps(config));path.chmod(0o600)
                        env=dict(pg_suites.clean_env(),CJ_E2E_CONNINFO=str(path),
                                 PYTHONPATH=pg_suites.pythonpath(ROOT/'backend/memory_withdrawal/tests'))
                        result=subprocess.run([sys.executable,'-B',str(ROOT/'backend/memory_withdrawal/tests'/script),*args],env=env)
                        if result.returncode:raise SystemExit(result.returncode)
            sys.exit(0)
        with pg_suites.cluster('item_api',port=55818,role='cj_c_item_api',root=root/'pg',socket=root/'s') as config:
            with psycopg.connect(**config,autocommit=True) as conn:
                migrate.up(conn,migrate.load(),44)
            path=root/'conninfo.json';path.write_text(json.dumps(config));path.chmod(0o600);exercise(root,path)
