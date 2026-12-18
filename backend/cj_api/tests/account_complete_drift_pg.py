"""#3031 actual local HTTP + restricted PG: a complete account cleanup is final.

After the account operation completes, the registry file changes. Restricted
progress (GET), the original device report and the host resume keep returning
online_status=complete, with blocked=false and the request revision unchanged.
An already latched complete operation also reads complete without being
rewritten. An unfinished account operation still latches blocked.
Component inventories only; no claim about the full registry.
"""
import json,os,sys,tempfile,time
from dataclasses import replace
from pathlib import Path
from fastapi.testclient import TestClient
import psycopg
from cj_api.local_app import create_local_app,LocalDatabase,scope_for
from cj_api.local_cleanup import Configuration,Runtime
from cj_api.local_worker_context import checker_for
from cj_cleanup.core import encode,digest
from cj_cleanup.device_bridge import TARGETS
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'scripts'))
import dev_auth


def exercise(root,conninfo):
    config=json.loads(conninfo.read_text());auth=root/'auth';dev_auth.init(auth,['alice','carol'])
    tokens={s:dev_auth.token(auth,s,30) for s in ('alice','carol')}
    target='business/feedback-private-actions';registry=root/'registry.json'
    document=dict(version='complete-drift-proof',stores=[dict(id='business',objects=[
        dict(id='feedback-private-actions',cleanup_protocol='CLEANUP@1.1',objects=['cj_feedback_action','cj_feedback_scope'])])])
    original=encode(document);registry.write_bytes(original)
    described=json.loads(original);described['stores'][0]['objects'][0]['sensitive_fields']='changed description'
    added=json.loads(original);added['stores'][0]['objects'].append(dict(id='later',cleanup_hook='UNIMPLEMENTED'))
    drifts=(encode(described),encode(added),original+b'\n')
    options=Configuration({'test-cleanup':b'synthetic-local-cleanup-key-00000'},'test-cleanup',3600,(target,),registry,clock=time.time)

    def expect(response,code=200):
        assert response.status_code==code,('unexpected HTTP status',response.status_code,response.text)
        return response.json()

    def state(operation):
        with psycopg.connect(**config) as conn:
            root_row=conn.execute('SELECT xmin::text,blocked,t::text FROM cj_cleanup_operation t WHERE operation_id=%s',(operation,)).fetchone()
            steps=conn.execute('SELECT xmin::text,t::text FROM cj_cleanup_step t WHERE operation_id=%s ORDER BY target',(operation,)).fetchall()
            results=conn.execute('SELECT t::text FROM cj_cleanup_domain_result t WHERE operation_id=%s ORDER BY invocation_id',(operation,)).fetchall()
            revision=conn.execute('SELECT revision FROM cj_cleanup_request WHERE operation_id=%s',(operation,)).fetchone()[0]
        return (root_row,steps,results),revision

    with TestClient(create_local_app(conninfo_path=conninfo,auth_dir=auth,cleanup_configuration=options)) as client:
        def post(path,value,scheme='Bearer',token=tokens['alice'],code=200):
            return expect(client.post(path,content=encode(value),headers={'Authorization':scheme+' '+token,'Content-Type':'application/octet-stream'}),code)
        post('/v1/feedback',dict(action_id='feedback',problem='synthetic alice',expectation='',references=[]))
        device=post('/v1/cleanup-devices',dict(version='CLEANUP-DEVICE@1',action_id='register',device_id='alice-device',state_ref=digest(b'alice')))
        prepared=post('/v1/account-cleanup-operations',dict(version='CLEANUP-API@1',action_id='prepare',binding_id=device['binding_id']))
        op=prepared['operation_id'];url='/v1/account-cleanup-operations/'+op;cleanup={'Authorization':'Cleanup '+prepared['progress_token']}
        done=post(url+'/confirmation',dict(version='CLEANUP-API@1',registry_digest=prepared['registry_digest'],confirmation='DELETE_ACCOUNT'))
        assert done['business_access']=='revoked' and done['online_status']=='complete'
        before,revision=state(op)
        assert before[0][1] is False
        # 1. Restricted progress after each drift: complete, no write, same revision.
        for raw in drifts:
            registry.write_bytes(raw)
            progress=expect(client.get(url,headers=cleanup))
            assert progress['online_status']=='complete' and progress['revision']==revision,progress
            assert state(op)==(before,revision)
        print('PASS GET progress after description/new-object/whitespace registry drift: online_status complete, blocked=false, revision and rows unchanged')
        # 2. The original device report under drift: never re-audits the
        # complete operation (the device call row itself is new device progress).
        registry.write_bytes(drifts[1])
        call=post('/v1/cleanup-device-calls',dict(version='CLEANUP-DEVICE@1',binding_id=device['binding_id'],reason='session_invalid'),
                  scheme='Device',token=device['device_token'])
        assert call['call']['operation_id']==op and call['call']['reason']=='account_cleanup'
        receipt=dict(version='CLEANUP-DEVICE@1',action_id='device-result',operation_id=op,invocation_id=call['call']['invocation_id'],
            binding_id=device['binding_id'],request_digest=call['request_digest'],outcome='confirmed')
        assert post('/v1/cleanup-device-receipts',receipt,scheme='Cleanup',token=call['receipt_token'])['state']=='confirmed'
        assert state(op)[0]==before
        progress=expect(client.get(url,headers=cleanup));revision=progress['revision']
        assert progress['online_status']=='complete' and state(op)==(before,revision)
        # 3. Host resume (local worker path) under drift.
        runtime=Runtime(LocalDatabase(conninfo),options,scope_for)
        claims=runtime.issuer.verify(prepared['progress_token'],purpose='progress',operation_id=op)
        resumed=runtime.host_gateway(checker_for(auth)).resume(claims.subject_digest,op)
        assert resumed['online_status']=='complete' and state(op)==(before,revision)
        print('PASS original device report and host resume under drift: complete operation never re-audited, root/step rows and revision unchanged')
        # 4. Already latched complete operation (pre-#3031 audit): complete, not rewritten.
        with psycopg.connect(**config) as conn:
            conn.execute('UPDATE cj_cleanup_operation SET blocked=true WHERE operation_id=%s',(op,))
        latched,revision=state(op)
        assert latched[0][1] is True
        for raw in (original,drifts[0]):
            registry.write_bytes(raw)
            progress=expect(client.get(url,headers=cleanup))
            assert progress['online_status']=='complete' and progress['revision']==revision,progress
        resumed=runtime.host_gateway(checker_for(auth)).resume(claims.subject_digest,op)
        assert resumed['online_status']=='complete' and state(op)==(latched,revision)
        print('PASS already latched complete account operation: GET/resume read complete, blocked stays true, no rewrite, same revision')

    # 5. Unfinished account operation (device and metadata steps still open):
    # drift still latches blocked and changing back never unlatches.
    meta_registry=root/'metadata-registry.json'
    meta_inventory=(target,'business/cleanup-metadata',*TARGETS)
    meta_document=dict(version='complete-drift-unfinished',stores=[
        dict(id='business',objects=[dict(id=n.split('/')[1],cleanup_protocol='CLEANUP@1.1') for n in meta_inventory[:2]]),
        dict(id='device-cache',objects=[dict(id=n.split('/')[1],cleanup_protocol='CLEANUP@1.1') for n in TARGETS])])
    meta_original=encode(meta_document);meta_registry.write_bytes(meta_original)
    meta_options=replace(options,inventory=meta_inventory,registry_path=meta_registry)
    with TestClient(create_local_app(conninfo_path=conninfo,auth_dir=auth,cleanup_configuration=meta_options)) as client:
        def post(path,value,scheme='Bearer',token=tokens['carol'],code=200):
            return expect(client.post(path,content=encode(value),headers={'Authorization':scheme+' '+token,'Content-Type':'application/octet-stream'}),code)
        post('/v1/feedback',dict(action_id='feedback',problem='synthetic carol',expectation='',references=[]))
        device=post('/v1/cleanup-devices',dict(version='CLEANUP-DEVICE@1',action_id='register',device_id='carol-device',state_ref=digest(b'carol')))
        prepared=post('/v1/account-cleanup-operations',dict(version='CLEANUP-API@1',action_id='prepare',binding_id=device['binding_id']))
        op=prepared['operation_id'];url='/v1/account-cleanup-operations/'+op;cleanup={'Authorization':'Cleanup '+prepared['progress_token']}
        awaiting=post(url+'/confirmation',dict(version='CLEANUP-API@1',registry_digest=prepared['registry_digest'],confirmation='DELETE_ACCOUNT'))
        assert awaiting['online_status'] not in ('complete','blocked'),awaiting
        assert any(s['state']!='confirmed' for s in awaiting['steps'])
        (unfinished,_,_),revision=state(op)
        assert unfinished[1] is False
        changed=json.loads(meta_original);changed['stores'][0]['objects'][0]['sensitive_fields']='changed description'
        meta_registry.write_bytes(encode(changed))
        progress=expect(client.get(url,headers=cleanup))
        assert progress['online_status']=='blocked' and progress['status']=='blocked' and progress['revision']==revision+1,progress
        assert state(op)[0][0][1] is True
        meta_registry.write_bytes(meta_original)
        progress=expect(client.get(url,headers=cleanup))
        assert progress['online_status']=='blocked' and state(op)[0][0][1] is True
        print('PASS unfinished account operation: drift still latches blocked (revision+1), changing back does not unlatch')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='g2c-complete-drift-') as temp:
        exercise(Path(temp),Path(os.environ['CJ_E2E_CONNINFO']))
        from account_pin_pg import exercise_pin
        exercise_pin(Path(temp),Path(os.environ['CJ_E2E_CONNINFO']))
        from account_pin_history_pg import exercise_history
        exercise_history(Path(temp),Path(os.environ['CJ_E2E_CONNINFO']))
        from account_pin_denial_pg import exercise_denial
        exercise_denial(Path(temp),Path(os.environ['CJ_E2E_CONNINFO']))
