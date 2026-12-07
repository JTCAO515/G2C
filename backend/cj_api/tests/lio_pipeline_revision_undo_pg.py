"""Default generation v1 -> scoped v2 -> native4 undo v3, Card3 and a moved Trip head (#2417).

The base production factory (lio_pipeline_models_pg) saves v1 through the default
generation and C's sole selected writer. On that conversation this test presses the
original less-walking control: the same pipeline sources compose the selected writer
and save v2, while their adjustment authority and original check (local_lio_pipeline_sources)
admit only the adjustment's own Trip head. The native4 undo route restores v1's exact bytes as v3;
its original receipt is read back and replayed without re-signing, and the timeline
still projects each save receipt's own revision as Card3. The same control is then
pressed again on v3, but a concurrent undo moves the head to v4 after the adjustment
was selected and before its sources are captured: the authority recheck refuses it
before the original check is reached, nothing is written and v4 stays current. A
refusal by the original check alone happens before the writer as well (it raises in
_require_adjustment and is checked again in the commit's final callback); this test
calls that check directly with other heads rather than through a separate RUN.

The v2 here comes from a scoped adjustment; a second plain plan-now on a saved Trip
(regenerate, keeping the traveller's own items, #2422) is covered by
lio_pipeline_replan_pg.py. HTTP suppliers and models are fixtures; nothing real is called.
"""
from dataclasses import replace
from hashlib import sha256
import json
from unittest.mock import patch

import lio_pipeline_models_pg as pipeline
import lio_exploration_flow_pg as native
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator,FormatChecker
from cj_api.local_app import ISSUER,scope_for
from cj_api import local_lio_pipeline_sources as sources
from cj_memory.api_scope_hold import ApiMemoryScopeHolder
from cj_trip.confirmation import ConfirmationSigner
from cj_trip.lio_history import TripHead,plan_action_id
from cj_trip.postgres import Repository
from cj_trip.rich_undo_sources import ApiRichUndoSources
from contracts.message.check_lio_v4 import SCHEMA,REGISTRY,_card3

CARD3=Draft202012Validator(dict(**{'$defs':SCHEMA['$defs'],'$ref':'#/$defs/Card3'}),
                           registry=REGISTRY,format_checker=FormatChecker())
REFUSED={'zh':'这次没能保存这一项调整，原行程保留。','en':'I could not save this change. I kept your itinerary.'}


def main():
    run_original=native.run_worker.run_once
    read_original=TestClient.get
    receipt_original=Repository.rich_plan_receipt
    app_original=native.create_local_app
    publisher_original=sources.PipelineSources.publisher
    capture_original=sources.capture_adjustment_sources
    owner=scope_for(ISSUER,native.SUBJECT)
    current={};seen=set();checked=[];heads=[];authorized=[];moved=[]

    def create(**kwargs):
        database=kwargs['database']
        config=kwargs['lio_profile_epoch_reader'].collection
        return app_original(**kwargs,lio_rich_undo_sources=ApiRichUndoSources(database,ApiMemoryScopeHolder(database,config)))

    def run(*args,**kwargs):
        current.update(args=args,kwargs=kwargs)
        return run_original(*args,**kwargs)

    def publisher(bundle,checks,*,adjustment=None):
        # Observe the composed original check of local_lio_pipeline_sources in this
        # test's own RUNs: the captured head must pass and any other head must not.
        result=publisher_original(bundle,checks,adjustment=adjustment)
        message=bundle.binding.message_id
        if not message.startswith('rev-'):return result
        real=result.check_lio_original
        def observed(candidate,stored,expected):
            verdict=real(candidate,stored,expected)
            heads.append((message,expected,verdict))
            if verdict is True:
                for wrong in (replace(expected,version=expected.version+1),
                              replace(expected,content_sha256='0'*64),None):
                    assert real(candidate,stored,wrong) is False,('another Trip head admitted',wrong)
            return verdict
        result.check_lio_original=observed
        if adjustment is not None:
            authority=result.adjustment_authority
            def admitted(candidate,stored,scope):
                verdict=authority(candidate,stored,scope)
                authorized.append((message,scope.head,verdict))
                return verdict
            result.adjustment_authority=admitted
        return result

    def revision(database,trip_id):
        with database.connect(owner)as db:
            version,raw=db.execute('SELECT version,content FROM cj_trip_record WHERE trip_id=%s',(trip_id,)).fetchone()
        return version,bytes(raw)

    def written(database,run_id):
        with database.connect(owner)as db:
            receipts,=db.execute('SELECT count(*) FROM cj_trip_receipt WHERE action_id=%s',(plan_action_id(run_id),)).fetchone()
            bases,=db.execute('SELECT count(*) FROM cj_trip_needs_basis WHERE run_id=%s',(run_id,)).fetchone()
        return receipts,bases

    def send(api,headers,cid,locale,text,mid):
        raw=json.dumps(dict(version='LIO-message.4',message_id=mid,conversation_id=cid,
                            locale=locale,text=text),ensure_ascii=False).encode()
        accepted=api.post('/v4/lio/messages',headers=headers,content=raw)
        assert accepted.status_code==200,accepted.status_code
        result,=run_original(*current['args'],**current['kwargs'])
        assert result.status=='completed',(locale,mid,result.status)
        timeline=read_original(api,'/v4/lio/timeline',headers=headers,params=dict(conversation_id=cid))
        assert timeline.status_code==200,timeline.text
        return result,timeline.json()['messages'][-1]

    def undo(api,headers,cid,action_id,*,expected_version,original,restore):
        history=read_original(api,'/v4/lio/trip',headers=headers,params=dict(conversation_id=cid))
        assert history.status_code==200,history.text
        target=history.json()['undo_target']
        assert ((target['expected_version'],target['original_hash'],target['restore_hash'])
                ==(expected_version,sha256(original).hexdigest(),sha256(restore).hexdigest())),target
        request=json.dumps(dict(version='LIO-trip-undo.4',action_id=action_id,conversation_id=cid,target=target)).encode()
        restored=api.post('/v4/lio/trip-undos',headers=headers,content=request)
        assert restored.status_code==200 and restored.json()['committed'] is True,restored.text
        return request,target,restored.json()

    def card(row,trip_id,version,raw):
        trip=row['trip']
        CARD3.validate(trip);_card3(trip)
        assert (trip['trip_id'],trip['trip_version'],trip['content_version'],trip['content_sha256'])==(
            trip_id,version,'structured.4',sha256(raw).hexdigest()),(row['message_id'],trip['trip_version'])

    def check_case(api,headers,locale,cid,row):
        database=current['args'][0]
        trip_id=row['trip']['trip_id']
        assert revision(database,trip_id)[0]==1 and row['trip']['trip_version']==1
        v1=revision(database,trip_id)[1]
        base=row['message_id']
        control=next((button['send_text']for button in row['exits']if button['id']=='less_walking'),None)
        assert control is not None,row['exits']
        with patch.object(Repository,'rich_plan_receipt',receipt_original), \
                patch.object(sources.PipelineSources,'publisher',publisher):
            # 1. The original control: the same pipeline sources save v2 at v1's head.
            second='rev-'+locale+'-adjust'
            outcome,adjusted=send(api,headers,cid,locale,control,second)
            assert adjusted['trip'] is not None,adjusted['answer']
            version,v2=revision(database,trip_id)
            assert version==2 and v2!=v1 and json.loads(v2)['content_version']=='structured.4'
            card(adjusted,trip_id,2,v2)
            mine=[(expected,verdict)for message,expected,verdict in heads if message==second]
            assert mine and all(row==(TripHead(trip_id,1,sha256(v1).hexdigest()),True)for row in mine),mine
            granted=[(head,verdict)for message,head,verdict in authorized if message==second]
            assert granted and all(row==(TripHead(trip_id,1,sha256(v1).hexdigest()),True)for row in granted),granted
            with database.connect(owner)as db:
                committed,=db.execute('SELECT committed_version FROM cj_trip_receipt WHERE action_id=%s',
                                      (plan_action_id(outcome.run_id),)).fetchone()
                basis,=db.execute('SELECT source_input FROM cj_trip_needs_basis WHERE run_id=%s',(outcome.run_id,)).fetchone()
            scope=json.loads(bytes(basis))['scoped_adjustment']
            assert committed==2 and (scope['version'],scope['content_sha256'])==(1,sha256(v1).hexdigest())
            # 2. Native4 undo restores v1's exact bytes as v3; the receipt is read back and replayed unsigned.
            action='rev-undo-'+locale
            request,target,receipt=undo(api,headers,cid,action,expected_version=2,original=v2,restore=v1)
            assert revision(database,trip_id)==(3,v1)
            observed=read_original(api,'/v4/lio/trip-undo-receipts',headers=headers,params=dict(
                action_id=action,conversation_id=cid,target=json.dumps(target)))
            assert observed.status_code==200 and observed.json()==receipt,observed.text
            with patch.object(ConfirmationSigner,'issue',side_effect=AssertionError('original undo receipt re-signed')):
                again=api.post('/v4/lio/trip-undos',headers=headers,content=request)
            assert again.status_code==200 and again.json()==receipt,again.text
            assert revision(database,trip_id)==(3,v1)
            # 3. Card3 rows keep each save receipt's own revision after the undo.
            page=read_original(api,'/v4/lio/timeline',headers=headers,params=dict(conversation_id=cid))
            assert page.status_code==200,page.text
            rows={row['message_id']:row for row in page.json()['messages']}
            card(rows[base],trip_id,1,v1);card(rows[second],trip_id,2,v2)
            # 4. The same control on v3; a concurrent undo moves the head to v4 after the
            # adjustment was selected and before its sources are captured.
            third='rev-'+locale+'-moved'
            def concurrent(host,worker,binding,view,authorization,document):
                assert binding.message_id==third and authorization.selection.scope.head==TripHead(
                    trip_id,3,sha256(v1).hexdigest())
                undo(api,headers,cid,'rev-concurrent-undo-'+locale,expected_version=3,original=v1,restore=v2)
                assert revision(database,trip_id)==(4,v2)
                moved.append(third)
                return capture_original(host,worker,binding,view,authorization,document)
            with patch.object(sources,'capture_adjustment_sources',concurrent):
                refused,last=send(api,headers,cid,locale,control,third)
            assert moved[-1]==third and last['trip'] is None and last['answer'].startswith(REFUSED[locale]),last['answer']
            assert revision(database,trip_id)==(4,v2) and written(database,refused.run_id)==(0,0)
            # The refusal is the authority recheck of the moved head (v3 selected, v4 captured),
            # before any original check or writer runs.
            assert [(head,verdict)for message,head,verdict in authorized if message==third]==[
                (TripHead(trip_id,3,sha256(v1).hexdigest()),False)],authorized
            assert not [row for row in heads if row[0]==third],heads
        checked.append(locale)
        print('PASS '+locale+' default generation v1 -> scoped v2 at its own head -> native4 undo v3 exact bytes, '
              'unsigned receipt replay, receipt-bound Card3 v1/v2; moved head refused by authority recheck with no write',flush=True)

    def read(self,url,**kwargs):
        if url!='/v4/lio/timeline':return read_original(self,url,**kwargs)
        observe_generation=Repository.rich_plan_receipt
        def receipt(repository,binding):
            observe=receipt_original if binding.message_id.startswith('rev-') else observe_generation
            return observe(repository,binding)
        # The base fixture counts its own generation receipts; this test's extra
        # RUNs are read through the same real reader without that observer.
        with patch.object(Repository,'rich_plan_receipt',receipt):
            response=read_original(self,url,**kwargs)
        if response.status_code!=200:return response
        page=response.json();rows=page['messages']
        if not rows:return response
        row=rows[-1];mid=row['message_id']
        if mid in seen or mid not in ('flow4-zh-0-plan','flow4-en-0-plan'):return response
        seen.add(mid)
        check_case(self,kwargs['headers'],mid.split('-')[1],page['conversation_id'],row)
        return response

    with patch.object(native.run_worker,'run_once',run),patch.object(TestClient,'get',read), \
            patch.object(native,'create_local_app',create):
        pipeline.main(production=True,cases=(0,),followups=False)
    assert checked==['zh','en'],checked
    print('PASS ZH/EN default generation scoped second save, native4 undo/receipt/Card3 and moved-head refusal; fixture HTTP/0 real',flush=True)


if __name__=='__main__':main()
