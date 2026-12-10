"""#2622: an unreadable stored Memory row gives a fence-only RUN (CJ_LIO_MEMORY_FENCE_ONLY=on): no Memory for the model, and
every fence of a history run is still checked at publication (identity, scope epoch, erased original messages, incomplete
erasure actions). Real typed storage and the real runtime role; the faults are written by the test's owner connection."""
from hashlib import sha256
import json,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch

import psycopg
from cj_strict_json import compact
from cj_memory.domain import Service
from cj_memory.runtime import FENCE_ONLY,RuntimeDenied,RuntimeMemory,Selection
from cj_memory_jobs.collection_app import create_collection_app
from cj_run.core import Binding
from source_graph_pg import exercise as seed

ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'scripts'))
import migrate,pg_suites


def denied(run,binding,reason):
    try:
        with run.hold(binding):pass
    except RuntimeDenied:pass
    else:raise AssertionError(reason)


def exercise(root,path):
    owner=json.loads(path.read_text())
    fixture=seed(root,path);token=fixture['tokens']['graph-alice']
    host=create_collection_app(conninfo_path=path,auth_dir=fixture['auth'],resolve_collection=lambda principal:None).state.memory_history
    c=host.service
    identity={'changed':False}

    def start(context):
        repo,principal,guard=c._binding(context,token)
        def admit(stage):
            guard(stage)
            return (principal,repo.scope+'-other') if identity['changed'] else (principal,repo.scope)
        receipt=context.send_status('source','origin').stored.receipt
        binding=Binding(repo.scope,receipt.conversation_id,receipt.generation,receipt.message_id,receipt.run_id,receipt.sequence)
        ref=dict(conversation_id=receipt.conversation_id,generation=receipt.generation,sequence=receipt.sequence,
                 message_id=receipt.message_id,input_sha256=receipt.input_sha256)
        runtime=RuntimeMemory(Service(repo),admit,Selection('self',frozenset({'pace'}),32768))
        return runtime,binding,ref,repo

    def capture(context):
        runtime,binding,ref,_=start(context)
        return runtime.capture_history(binding,[ref],decision_source_sha256s=[]),binding,ref

    def in_history(operation):
        holder=[]
        def run(context):
            holder.append(operation(context))
            return b'done'
        host.boundary.with_history_context(token,run)
        return holder[0]

    def owner_sql(sql,args=()):
        with psycopg.connect(**owner,autocommit=True) as conn:
            return conn.execute(sql,args)

    scope=fixture['scope'];digest=sha256(scope.encode()).hexdigest()
    readable,_,_=in_history(capture)
    assert b'very slow pace' in readable.payload and not readable.epoch_only
    assert readable.memory_unavailable is False      # #2721
    print('PASS readable Memory is given to the model unchanged')

    faults=(("projection mismatch","UPDATE cj_memory_item SET slot='pace-broken' WHERE scope=%s AND status='active'",
             "UPDATE cj_memory_item SET slot='pace' WHERE scope=%s AND status='active'"),
            ("unreadable bytes","UPDATE cj_memory_item SET original_input=convert_to('not json','UTF8') WHERE scope=%s AND status='active' RETURNING original_input",
             None))
    saved=owner_sql("SELECT original_input FROM cj_memory_item WHERE scope=%s AND status='active'",(scope,)).fetchone()[0]
    for name,breaking,_ in faults:
        owner_sql(breaking,(scope,))
        with patch.dict(os.environ,{FENCE_ONLY:'off'}):
            try:in_history(capture)
            except RuntimeDenied:pass
            else:raise AssertionError(name+': switch off admitted unreadable Memory')
        with patch.dict(os.environ,{FENCE_ONLY:'on'}):
            run,binding,ref=in_history(capture)
            assert run.epoch_only and run.erasure_protocol=='MEMORY-HISTORY-ERASURE-FENCE@1'
            assert run.memory_unavailable is True    # #2721: the answer's status says "cannot be read", not "none saved"
            assert json.loads(run.payload)=={'version':'MEMORY-RUN-CONSUME@1','items':[]},name
            with run.hold(binding) as check:check()                       # a normal answer can complete
            identity['changed']=True
            denied(run,binding,name+': identity change admitted')
            identity['changed']=False
            owner_sql('UPDATE cj_memory_scope SET epoch=epoch+1 WHERE scope=%s',(scope,))
            denied(run,binding,name+': a Memory change during the RUN admitted')
        owner_sql("UPDATE cj_memory_item SET slot='pace',original_input=%s WHERE scope=%s AND status='active'",(saved,scope))
        print('PASS '+name+': switch off denies; on gives no Memory, completes, and denies on identity or epoch change')

    owner_sql(faults[0][1],(scope,))
    with patch.dict(os.environ,{FENCE_ONLY:'on'}):
        run,binding,ref=in_history(capture)
        with run.hold(binding) as check:check()
        # The current original message erased: the reference fence (not the epoch) refuses publication.
        message=sha256(compact(ref,sort_keys=True,ensure_ascii=True,allow_nan=True)).hexdigest()
        owner_sql("INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256) VALUES(%s,'message',%s)",(digest,message))
        denied(run,binding,'erased original message admitted')
        try:in_history(capture)
        except RuntimeDenied:pass
        else:raise AssertionError('fresh fence-only capture admitted an erased original message')
        owner_sql("DELETE FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='message'",(digest,))
        run,binding,ref=in_history(capture)
        epoch=run.snapshot.epoch
        # An erasure whose history capture is incomplete (no coverage row): publication is refused.
        owner_sql("INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256,original_input_sha256,operation_id,item_version,scope_epoch) "
                  "VALUES(%s,'action',%s,%s,'erase-pending',9,%s)",(digest,'a'*64,'b'*64,epoch))
        denied(run,binding,'incomplete erasure action admitted')
    print('PASS fence-only history run still refuses erased original messages and incomplete erasure actions')
    print('PASS #2622 fence-only run on real typed storage; no production claim')


if __name__=='__main__':
    with patch.dict(os.environ,{'CJ_ENV':'local'}),tempfile.TemporaryDirectory(prefix='c-fence-only-') as folder:
        root=Path(folder)
        if os.environ.get('CJ_E2E_CONNINFO'):
            exercise(root,Path(os.environ['CJ_E2E_CONNINFO']))
            sys.exit(0)
        with pg_suites.cluster('fence_only',port=55819,role='cj_c_fence_only',root=root/'pg',socket=root/'s') as config:
            with psycopg.connect(**config,autocommit=True) as conn:
                migrate.up(conn,migrate.load(),migrate.load()[-1]['version'])
            path=root/'conninfo.json';path.write_text(json.dumps(config));path.chmod(0o600)
            exercise(root,path)
