"""A second plan-now on a saved Trip regenerates the plan (#2422).

The base production factory (lio_pipeline_models_pg, named case 2) saves v1 with the
traveler's fixed meetup at a matched Beijing Hotel plus suggested sights, meals,
lodging anchors and transfers. The traveler then says "Plan now" again on the same
conversation. The selected pipeline keeps only the traveler's own items (user
provided or known fixed) byte for byte and replaces everything else with a new
skeleton, saving v2. The kept meetup's own v1 observation is the only v1 record
rejoined to the new validation source; observations of replaced v1 items are
refused whether they stay on their old item or are moved onto a new one. Native4
undo restores v1's exact bytes as v3, and the timeline still projects each save
receipt's own revision as Card3.

HTTP suppliers and models are fixtures; nothing real is called.
"""
from copy import deepcopy
from hashlib import sha256
import json
from unittest.mock import patch

import httpx
import lio_pipeline_models_pg as pipeline
import lio_exploration_flow_pg as native
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator,FormatChecker
from cj_agent.draft import DraftRejected
from cj_api.local_app import ISSUER,scope_for
from cj_draft import lio_rich
from cj_draft.rich_adjustment import _item_refs,_key
from cj_draft.rich_replan import kept
from cj_memory.api_scope_hold import ApiMemoryScopeHolder
from cj_trip.lio_history import plan_action_id
from cj_trip.postgres import Repository
from cj_trip.rich_undo_sources import ApiRichUndoSources
from contracts.message.check_lio_v4 import SCHEMA,REGISTRY,_card3

CARD3=Draft202012Validator(dict(**{'$defs':SCHEMA['$defs'],'$ref':'#/$defs/Card3'}),
                           registry=REGISTRY,format_checker=FormatChecker())
PLAN={'zh':'直接出方案','en':'Plan now'}
CASE=2   # the base factory's named case: the fixed meetup is at a matched Beijing Hotel


def _cell(function,name):
    return function.__closure__[function.__code__.co_freevars.index(name)].cell_contents


def main():
    run_original=native.run_worker.run_once
    read_original=TestClient.get
    receipt_original=Repository.rich_plan_receipt
    app_original=native.create_local_app
    evidence_original=lio_rich.replan_evidence
    owner=scope_for(ISSUER,native.SUBJECT)
    current={};seen=set();checked=[]

    def create(**kwargs):
        database=kwargs['database']
        config=kwargs['lio_profile_epoch_reader'].collection
        return app_original(**kwargs,lio_rich_undo_sources=ApiRichUndoSources(database,ApiMemoryScopeHolder(database,config)))

    def run(*args,**kwargs):
        current.update(args=args,kwargs=kwargs)
        return run_original(*args,**kwargs)

    def revision(database,trip_id):
        with database.connect(owner)as db:
            version,raw=db.execute('SELECT version,content FROM cj_trip_record WHERE trip_id=%s',(trip_id,)).fetchone()
        return version,bytes(raw)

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

    def card(row,trip_id,version,raw):
        trip=row['trip']
        CARD3.validate(trip);_card3(trip)
        assert (trip['trip_id'],trip['trip_version'],trip['content_version'],trip['content_sha256'])==(
            trip_id,version,'structured.4',sha256(raw).hexdigest()),(row['message_id'],trip['trip_version'])

    def own_keys(items):
        return {_key(ref)for item in items for ref in _item_refs(item)if ref is not None}

    def check_case(api,headers,locale,cid,row):
        database=current['args'][0]
        trip_id=row['trip']['trip_id']
        version,v1=revision(database,trip_id)
        assert version==1 and row['trip']['trip_version']==1
        before=json.loads(v1)
        mine=[item for item in before['items']if kept(item)]
        replaced=[item for item in before['items']if not kept(item)]
        assert mine and {item['kind']for item in replaced}>={'sight','meal'},[item['kind']for item in replaced]
        sourced=[item for item in mine if item['place'].get('source')is not None]
        assert sourced,'the named fixed meetup should carry its own v1 place observation'
        base=row['message_id']
        replan='flow4-'+locale+'-'+str(CASE)+'-replan'   # the base fixture answers this case's named meetup
        probes=[];joined=[];fresh=set()

        def evidence(context,document,current_records,message):
            result=evidence_original(context,document,current_records,message)
            joined.extend(_key(record)for record in result[0])
            run_keys={_key(record)for record in current_records}
            fresh.update(run_keys)
            new=next(item for item in document['items']if item['kind']=='sight'and not kept(item))
            for old in replaced:
                if not [ref for ref in _item_refs(old)if ref is not None and _key(ref)not in run_keys]:continue
                moved=deepcopy(document);target=next(item for item in moved['items']if item['id']==new['id'])
                target['place']=deepcopy(old['place'])
                stayed=deepcopy(document);stayed['items'].append(deepcopy(old))
                for candidate in (moved,stayed):
                    refused(context,candidate,current_records,message,'item',old['id'])
                name=old['place']['name_en_source']
                if name is not None and _key(name)not in run_keys:
                    renamed=deepcopy(document);target=next(item for item in renamed['items']if item['id']==new['id'])
                    target['place']['name_en_source']=deepcopy(name)
                    refused(context,renamed,current_records,message,'name',old['id'])
            # v1 routes and lodging recommendations are never kept either.
            for kind,refs in (('route',[leg['source']for leg in before['legs']]),
                              ('lodging',[hotel['place']['source']for hotel in before['lodging']['recommendations']])):
                if not (document['legs']if kind=='route'else document['lodging']['recommendations']):continue
                for old in refs:
                    if old is None or _key(old)in run_keys:continue
                    changed=deepcopy(document)
                    if kind=='route':changed['legs'][0]['source']=deepcopy(old)
                    else:changed['lodging']['recommendations'][0]['place']['source']=deepcopy(old)
                    refused(context,changed,current_records,message,kind,old['reference'])
                    break
            return result

        def refused(context,candidate,current_records,message,kind,what):
            try:evidence_original(context,candidate,current_records,message)
            except DraftRejected as error:probes.append((kind,str(error)))
            else:raise AssertionError(('replaced v1 observation admitted',kind,what))

        fixture=httpx.MockTransport.handle_request
        wires=_cell(fixture,'wires');counted=len(wires)
        # The base fixture counts its own saves and model wires; this test's RUN and
        # reads are not part of them.
        with patch.object(Repository,'rich_plan_receipt',receipt_original):
            with patch.object(lio_rich,'replan_evidence',evidence):
                # 1. Plan now again: v2 keeps the traveler's own items and replaces the rest.
                outcome,answer=send(api,headers,cid,locale,PLAN[locale],replan)
            del wires[counted:]
            replanned(api,headers,cid,locale,database,trip_id,v1,before,mine,replaced,sourced,base,replan,
                      outcome,answer,probes,joined,fresh)

    def replanned(api,headers,cid,locale,database,trip_id,v1,before,mine,replaced,sourced,base,replan,
                  outcome,answer,probes,joined,fresh):
        assert answer['trip']is not None,answer['answer']
        version,v2=revision(database,trip_id)
        assert version==2 and v2!=v1
        after=json.loads(v2)
        assert after['content_version']=='structured.4' and after['title']==before['title']
        items={item['id']:item for item in after['items']}
        assert all(items.get(item['id'])==item for item in mine),[item['id']for item in mine]
        assert not items.keys()&{item['id']for item in replaced}
        assert {item['kind']for item in after['items']if not kept(item)}>={'sight','meal'}
        card(answer,trip_id,2,v2)
        # Only the kept items' own v1 observations rejoined; replaced ones were refused.
        assert joined and set(joined)<=own_keys(mine) and own_keys(sourced)<=set(joined),joined
        reasons={'item':'replanned item needs current original evidence','name':'replanned item needs current original evidence',
                 'route':'replanned route or lodging needs current original evidence',
                 'lodging':'replanned route or lodging needs current original evidence'}
        # This fixture's replaced names come from the current RUN or are absent, so no 'name' probe
        # fires here. Names and tips go through the same _item_refs check as place sources; the unit
        # tests in backend/draft/tests/test_rich_replan.py cover them on a structured.3 Trip only.
        assert {kind for kind,_ in probes}>={'item','route','lodging'},sorted({kind for kind,_ in probes})
        assert all(reason==reasons[kind]for kind,reason in probes),probes
        with database.connect(owner)as db:
            committed,=db.execute('SELECT committed_version FROM cj_trip_receipt WHERE action_id=%s',
                                  (plan_action_id(outcome.run_id),)).fetchone()
            basis,=db.execute('SELECT source_input FROM cj_trip_needs_basis WHERE run_id=%s',(outcome.run_id,)).fetchone()
        basis=json.loads(bytes(basis))
        records={_key(record)for record in basis['rich_source']['records']}
        assert committed==2 and 'scoped_adjustment'not in basis
        assert own_keys(sourced)<=records and not (own_keys(replaced)-fresh)&records
        assert own_keys(sourced)<={_key(entry['record'])for entry in basis['prior_trip_evidence']}
        # 2. Native4 undo restores v1's exact bytes as v3.
        history=read_original(api,'/v4/lio/trip',headers=headers,params=dict(conversation_id=cid))
        assert history.status_code==200,history.text
        target=history.json()['undo_target']
        assert ((target['expected_version'],target['original_hash'],target['restore_hash'])
                ==(2,sha256(v2).hexdigest(),sha256(v1).hexdigest())),target
        request=json.dumps(dict(version='LIO-trip-undo.4',action_id='replan-undo-'+locale,
                                conversation_id=cid,target=target)).encode()
        restored=api.post('/v4/lio/trip-undos',headers=headers,content=request)
        assert restored.status_code==200 and restored.json()['committed']is True,restored.text
        assert revision(database,trip_id)==(3,v1)
        # 3. Card3 rows keep each save receipt's own revision after the undo.
        page=read_original(api,'/v4/lio/timeline',headers=headers,params=dict(conversation_id=cid))
        assert page.status_code==200,page.text
        rows={row['message_id']:row for row in page.json()['messages']}
        card(rows[base],trip_id,1,v1);card(rows[replan],trip_id,2,v2)
        checked.append(locale)
        print('PASS '+locale+' plan-now on a saved Trip keeps '+str(len(mine))+' own items and replaces '+str(len(replaced))+
              '; only kept v1 observations rejoin ('+str(len(probes))+' replaced-observation probes refused); undo v3 = v1 bytes; Card3 v1/v2',flush=True)

    def read(self,url,**kwargs):
        if url!='/v4/lio/timeline':return read_original(self,url,**kwargs)
        observe_generation=Repository.rich_plan_receipt
        def receipt(repository,binding):
            observe=receipt_original if binding.message_id.endswith('-replan') else observe_generation
            return observe(repository,binding)
        with patch.object(Repository,'rich_plan_receipt',receipt):
            response=read_original(self,url,**kwargs)
        if response.status_code!=200:return response
        page=response.json();rows=page['messages']
        if not rows:return response
        row=rows[-1];mid=row['message_id']
        if mid in seen or mid not in ('flow4-zh-'+str(CASE)+'-plan','flow4-en-'+str(CASE)+'-plan'):return response
        seen.add(mid)
        check_case(self,kwargs['headers'],mid.split('-')[1],page['conversation_id'],row)
        return response

    with patch.object(native.run_worker,'run_once',run),patch.object(TestClient,'get',read), \
            patch.object(native,'create_local_app',create):
        pipeline.main(production=True,cases=(CASE,),followups=False)
    assert checked==['zh','en'],checked
    print('PASS ZH/EN plan-now regeneration on a saved Trip: own items kept, replaced observations refused, undo/Card3; fixture HTTP/0 real',flush=True)


if __name__=='__main__':main()
