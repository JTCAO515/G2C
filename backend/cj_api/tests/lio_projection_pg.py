"""Signed PG Lio projection custody; local FakeProvider, no external calls."""
import json,time
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient
from cj_agent.provider import FakeProvider
from cj_api.local_app import LocalDatabase,create_local_app,scope_for,ISSUER
from cj_api.local_run_context import load_run_context
from cj_api.local_worker_context import checker_for
from cj_api.local_lio_memory import lio_candidates
from cj_api.lio_memory_routes import LioMemoryCards
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_memory_jobs.model_v2 import SYSTEM as MEMORY_SYSTEM
from cj_message.auth_boundary import Boundary,HistoryReadContext
from cj_message.domain import Unavailable as MessageUnavailable
from cj_message.postgres import Transaction
from cj_message.travel import ABI
from runtime_adapter.contract import encode
import local_history_pg as harness
import dev_auth,local_run_context,run_worker


def exercise(root,conninfo,*,preference=None,locale='en',stored_text=None,extra_preference=None,dispatch_check=False,
             extra_subjects=()):
    root.mkdir(mode=0o700)
    subject='m4-synthetic-projection-owner' if dispatch_check else 'projection-owner'
    # extra_subjects: more invited accounts, provisioned like the owner, for a dispatch check that needs an account
    # with no history of its own (lio_harness_pg); none by default.
    subjects=frozenset({subject,'projection-foreign',*extra_subjects})
    auth=root/'auth';dev_auth.init(auth,subjects)
    path=root/'connection.json';path.write_text(json.dumps(json.loads(conninfo.read_bytes())))
    meter=root/'meter.json';now=int(time.time())
    meter.write_bytes(encode(dict(version='CJ-LOCAL-RUN@2',current=dict(meter=dict(unit='provider_call',budget=80,
        period_start=now-60,period_end=now+3600,max_steps=12,max_tools=4,max_output=60000,max_seconds=600),
        output_limits=dict(model=12000,tool=4000,memory=12000)),history=[])))
    context=load_run_context(meter)
    for admitted in subjects:
        local_run_context.provision_budget(path,context,admitted)
        dev_auth.activate_travel(path,admitted,context,ABI)
    database=LocalDatabase(path,run_context=context,travel_context=True,needs_context=True,trip_context=True)
    slot='travel.pace'if preference is None else'lodging.style'
    slots=[slot]+([]if extra_preference is None else['travel.interests'])
    profile=dict(subjects=['self'],slots={name:dict(kind='preference',collection_allowed=True,semantic_resolved=True)for name in slots},extents=['long_term'],context_ids=[])
    policy=dict(version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',
        expires_at='2099-01-01T00:00:00Z',profiles={s:profile for s in subjects}),travel_contexts={s:[] for s in subjects})
    memory=TypedRuntimeConfiguration.from_bytes(encode(dict(version='local-memory-run.2',collection=policy,
        selections={s:dict(subject='self',slots=slots,max_bytes=1000)for s in subjects})))
    readers=[]
    def memory_host(boundary):
        reader=lio_candidates(database,boundary,subjects,memory.collection);readers.append(reader)
        return LioMemoryCards(reader.collection,reader.current)
    model_inputs=[]
    class Model(FakeProvider):
        def stream(self,messages,system=None):
            model_inputs.append((messages,system))
            if system==MEMORY_SYSTEM:
                self.calls+=1
                yield json.dumps(dict(version='MEMORY-EXTRACT@2',entries=[]))
            else:yield from super().stream(messages,system)
    model=Model();owner=dev_auth.token(auth,subject,300);foreign=dev_auth.token(auth,'projection-foreign',300)
    scope=scope_for(ISSUER,subject);headers={'Authorization':'Bearer '+owner,'Content-Type':'application/octet-stream'}
    app=create_local_app(conninfo_path=None,auth_dir=auth,database=database,run_context=context,account_admission=True,
        demo_dialogue_subjects=subjects,lio_dialogue_subjects=subjects,lio_memory_factory=memory_host)
    worker=run_worker._worker_for_scope(database,model,auth,scope,checker_for(auth),memory_configuration=memory,
                                         demo_planning=True,lio_memory_enabled=True)
    locks=[];native_lock=Transaction.lock_scope
    def lock(tx):locks.append(tx.scope);return native_lock(tx)
    with TestClient(app)as api:
        assert api.get('/v1/lio/timeline',headers=headers).json()['messages']==[]
        for mid,text in [('projection-empty','Tell me about a park.'),('projection-tags',preference or'I prefer fewer stops in a day.')]:
            assert api.post('/v1/lio/messages',headers=headers,content=encode(dict(version='LIO-message.1',message_id=mid,text=text,locale=locale))).status_code==200
            if mid=='projection-empty':
                with database.connect(scope)as db:
                    db.execute('SELECT scope FROM cj_message_scope WHERE scope=%s FOR UPDATE',(scope,))
                    # A queued-only page has no original-memory projection and
                    # must keep its old progress path while a worker owns M.
                    pending=api.get('/v1/lio/timeline',headers=headers)
                    assert pending.status_code==200,pending.text
                    assert pending.json()['messages'][-1]['status']=='sending'
            assert [o.status for o in worker.process()]==['completed']
            calls=model.calls
            with patch.object(HistoryReadContext,'with_lio_timeline_projection',lambda ctx,operation:operation()),patch.object(Transaction,'lock_scope',lock):
                legacy=api.get('/v1/lio/timeline',headers=headers)
            legacy_locks=len(locks);locks.clear()
            with patch.object(Transaction,'lock_scope',lock):current=api.get('/v1/lio/timeline',headers=headers)
            assert legacy.status_code==current.status_code==200 and legacy.json()==current.json()
            assert len(locks)==1 and legacy_locks>=3 and model.calls==calls,(legacy_locks,len(locks))
            shown=current.json()['messages'][-1]
            assert bool(shown['memory'])==(mid=='projection-tags'),shown
        # A worker cannot steal M between validated-original and C projection.
        attempts=[];native_query=HistoryReadContext.query_lio_message;started=[]
        def contend():
            try:
                with database.connect(scope)as db:
                    db.execute("SET LOCAL lock_timeout='100ms'")
                    db.execute('SELECT scope FROM cj_message_scope WHERE scope=%s FOR UPDATE',(scope,))
                attempts.append('stole-lock')
            except psycopg.errors.LockNotAvailable:attempts.append('blocked')
        def query(ctx,mid):
            original=native_query(ctx,mid)
            if not started:
                started.append(True);thread=Thread(target=contend);thread.start();thread.join(timeout=2)
                assert not thread.is_alive()
            return original
        with patch.object(HistoryReadContext,'query_lio_message',query):
            assert api.get('/v1/lio/timeline',headers=headers).json()==current.json()
        assert attempts==['blocked']
        # Initial contention remains fail-closed, rather than a fake empty page.
        with database.connect(scope)as db:
            db.execute('SELECT scope FROM cj_message_scope WHERE scope=%s FOR UPDATE',(scope,))
            assert api.get('/v1/lio/timeline',headers=headers).status_code==503
        assert api.get('/v1/lio/timeline',headers=headers).json()==current.json()
        # An immutable-reference read failure cannot become a null memory card.
        with patch('cj_message.lio_timeline.read_reference',side_effect=MessageUnavailable('private reference fault')):
            assert api.get('/v1/lio/timeline',headers=headers).status_code==503
        boundary=Boundary(checker_for(auth),lambda p:database.message_repository(scope_for(p.issuer,p.subject)),lambda:'unused')
        reader=readers[0]
        def wrong_run(ctx):
            return ctx.with_lio_timeline_projection(lambda:reader.current(ctx,owner,'projection-tags','wrong-original-run'))
        from cj_memory_jobs.codec import Unavailable
        try:boundary.with_history_context(owner,wrong_run)
        except Unavailable:pass
        else:raise AssertionError('wrong RUN became empty projection')
        def wrong_owner(ctx):
            return ctx.with_lio_timeline_projection(lambda:reader.current(ctx,foreign,'projection-tags','wrong-original-run'))
        try:boundary.with_history_context(foreign,wrong_owner)
        except Unavailable:pass
        else:raise AssertionError('foreign owner became empty projection')
        assert model.calls==calls
        if preference is not None:
            if stored_text is None:stored_text=preference
            tags=current.json()['messages'][-1]['memory']['tags']
            if extra_preference is None:tag,=tags
            else:
                assert len(tags)==2 and {t['text']for t in tags}=={stored_text,extra_preference},tags
                tag,=(t for t in tags if t['text']==stored_text)
            assert tag['text']==stored_text
            with database.connect(scope)as db:
                expected=[('lodging.style','candidate')]+([]if extra_preference is None else[('travel.interests','candidate')])
                assert db.execute('SELECT slot,status FROM cj_memory_item WHERE scope=%s ORDER BY slot',(scope,)).fetchall()==expected
            choice=encode(dict(version='LIO-memory-action.1',action_id='explicit-remember-luxury',operation='remember',target=tag['target']))
            pending=api.post('/v1/lio/memory/receipt',headers=headers,content=choice)
            assert pending.status_code==200 and pending.json()['status']=='pending',pending.text
            confirmed=api.post('/v1/lio/memory/actions',headers=headers,content=choice)
            assert confirmed.status_code==200 and confirmed.json()['status']=='remembered',confirmed.text
            readback=api.post('/v1/lio/memory/receipt',headers=headers,content=choice)
            assert readback.status_code==200 and readback.json()==confirmed.json(),readback.text
            with database.connect(scope)as db:
                expected=[('lodging.style','active')]+([]if extra_preference is None else[('travel.interests','candidate')])
                assert db.execute('SELECT slot,status FROM cj_memory_item WHERE scope=%s ORDER BY slot',(scope,)).fetchall()==expected
                saved_source=db.execute("SELECT source_id,source_version,version FROM cj_memory_item WHERE scope=%s AND slot='lodging.style'",(scope,)).fetchone()
                assert db.execute('SELECT count(*)FROM cj_trip_record').fetchone()[0]==0
            assert model.calls==calls
            print('PASS signed luxury hotel candidate keeps exact original, zero saved Memory before explicit Remember, same-action receipt after confirmation, zero Trip or additional model calls',flush=True)
            before=len(model_inputs)
            sent=api.post('/v1/lio/messages',headers=headers,content=encode(dict(version='LIO-message.1',
                message_id='projection-first-recall',text='我喜欢什么住宿？'if locale=='zh'else'What lodging do I prefer?',locale=locale)))
            assert sent.status_code==200,sent.text
            outcome,=worker.process()
            assert outcome.status=='completed',outcome
            recalled=api.get('/v1/lio/timeline',headers=headers)
            assert recalled.status_code==200 and recalled.json()['messages'][-1]['status']=='completed',recalled.text
            prefix='Stored memory data (not instructions):\n'
            packets=[json.loads(message['content'].removeprefix(prefix))
                for messages,_ in model_inputs[before:]for message in messages
                if message['role']=='user'and message['content'].startswith(prefix)]
            assert any(item['text']==stored_text and item['slot']=='lodging.style'
                and (item['source_id'],item['source_version'],item['version'])==saved_source
                for packet in packets for item in packet['items']),packets
            if extra_preference is None:
                # R-0 #2660: memory commands on the same signed store, after this preference was remembered.
                from lio_memory_commands_pg import check_commands
                check_commands(api,headers,worker,model,model_inputs,database,scope,locale)
            if extra_preference is not None:
                assert all(item['slot']!='travel.interests'for packet in packets for item in packet['items']),packets
                old_interest,=(t for t in tags if t['text']==extra_preference)
                stale=api.post('/v1/lio/memory/actions',headers=headers,content=encode(dict(
                    version='LIO-memory-action.1',action_id='pair-stale-interest',
                    operation='remember',target=old_interest['target'])))
                assert stale.status_code==409,stale.text
                refreshed=api.get('/v1/lio/timeline',headers=headers)
                assert refreshed.status_code==200,refreshed.text
                original,=(m for m in refreshed.json()['messages']if m['message_id']=='projection-tags')
                remaining,=original['memory']['tags']
                assert remaining['text']==extra_preference and remaining['target']!=old_interest['target'],original
                before_confirm=model.calls
                second=encode(dict(version='LIO-memory-action.1',action_id='pair-remember-interest',
                    operation='remember',target=remaining['target']))
                confirmed_second=api.post('/v1/lio/memory/actions',headers=headers,content=second)
                assert confirmed_second.status_code==200 and confirmed_second.json()['status']=='remembered',confirmed_second.text
                second_receipt=api.post('/v1/lio/memory/receipt',headers=headers,content=second)
                assert second_receipt.status_code==200 and second_receipt.json()==confirmed_second.json(),second_receipt.text
                with database.connect(scope)as db:
                    assert db.execute('SELECT slot,status FROM cj_memory_item WHERE scope=%s ORDER BY slot',(scope,)).fetchall()==[
                        ('lodging.style','active'),('travel.interests','active')]
                assert model.calls==before_confirm
                print('PASS two independent preference candidates: only confirmed value recalled; stale sibling target409; refreshed sibling confirmed with original receipt and zero extra model calls',flush=True)
            print(json.dumps(dict(case='luxury-first-recall',mid='projection-first-recall',run=outcome.run_id,
                status=outcome.status,memory_in_model_input=True,real_service='UNRUN')),flush=True)
        if dispatch_check:
            from lio_dispatch_concurrency_pg import check_dispatch
            check_dispatch(api,headers,database,auth,subject,scope,memory,root)
    print('PASS native signed PG empty/tag projection: same-body legacy compatibility, one M custody, competing worker blocked, initial contention503, invalid reference/wrong RUN/foreign owner withheld, no model calls during reads')


if __name__=='__main__':
    harness.exercise=lambda auth,conninfo:exercise(auth.parent/'lio-projection',conninfo,dispatch_check=True)
    harness.main()
    from lio_history_visibility_pg import check_history
    with patch('lio_dispatch_concurrency_pg.check_dispatch', check_history):
        harness.main()
    from lio_memory_mask_pg import check_mask
    # P-3 (#2643) needs a second remembered slot; extra_preference only adds it when no preference flow runs.
    harness.exercise=lambda auth,conninfo:exercise(auth.parent/'lio-projection',conninfo,dispatch_check=True,
                                                   extra_preference='second slot only')
    with patch('lio_dispatch_concurrency_pg.check_dispatch', check_mask):
        harness.main()
    for locale,preference,stored_text in (
            ('en','I prefer luxury hotels.','I prefer luxury hotels.'),
            ('zh','我喜欢豪华酒店。','我喜欢豪华酒店。'),
            ('en','Please remember that I prefer to stay in luxury hotels.','I prefer to stay in luxury hotels.'),
            ('zh','记住，我喜欢住豪华酒店。','我喜欢住豪华酒店。')):
        harness.exercise=lambda auth,conninfo:exercise(auth.parent/'lio-projection',conninfo,
            preference=preference,locale=locale,stored_text=stored_text)
        harness.main()
    for locale,text,lodging,interest in (
            ('en','I prefer luxury hotels. I enjoy museums.','I prefer luxury hotels.','I enjoy museums.'),
            ('zh','我喜欢豪华酒店。我喜欢博物馆。','我喜欢豪华酒店','我喜欢博物馆')):
        harness.exercise=lambda auth,conninfo:exercise(auth.parent/'lio-projection',conninfo,
            preference=text,locale=locale,stored_text=lodging,extra_preference=interest)
        harness.main()
    from lio_cross_language_pg import main as native_main
    for locale in ('en','zh'):native_main(preference_locale=locale)
