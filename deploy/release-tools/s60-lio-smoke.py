"""Lio smoke (2026-11-28): one 2-day Beijing plan on the G2C@88 synthetic seat (the plan is saved to its
trip) and one ordinary follow-up question (its answer carries LIO-answer-followups.1 buttons). Structure only. Derived from s55-smoke.py; same login (G2C@88 synthetic seat) and runner."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import sys

from cj_strict_json import compact


CODE = Path(__file__).resolve().parent
# Private state (gates, evidence, logs, tokens) stays outside the repository; see README.md.
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
PROGRAM = """
from datetime import datetime,timezone
from hashlib import sha256
import json,sys,time
from urllib.parse import urlencode
from uuid import uuid4
from deploy.hk.server_smoke import request,SmokeResult

packet=json.load(sys.stdin)
deadline=datetime.fromisoformat(packet['ends_at'])
def left():return (deadline-datetime.now(timezone.utc)).total_seconds()
def post(route,body):
    assert left()>60
    return request(packet['credential'],route,document=body,timeout=25)[0]
def get(route,query):
    assert left()>20
    return request(packet['credential'],route+'?'+urlencode(query),timeout=25)[0]

def keys(value):return sorted(value) if isinstance(value,dict) else type(value).__name__

def send(text,conversation,v=2):
    body=dict(version='LIO-message.%d'%v,message_id=str(uuid4()),text=text,locale='zh')
    if conversation is None:body['new_conversation']=True
    else:body['conversation_id']=conversation
    return post('/v%d/lio/messages'%v,body)

def settle(conversation,message,v=2):
    while True:
        query=dict(conversation_id=conversation)
        if v==2:query['accepts']='LIO-answer-followups.1'
        page=get('/v%d/lio/timeline'%v,query)
        row=next((r for r in page['messages'] if r['message_id']==message),None)
        if row is not None and row['status'] in ('completed','failed'):return row
        assert left()>40,'timeline did not settle'
        time.sleep(5)

def ask():
    # flags-on readback 1: a fresh conversation on an ordinary question takes the answer path, so a
    # layout account gets layout split, the payment-guide action and 2-3 follow-up chips.
    sent=send('外国游客怎么用支付宝',None)
    row=settle(sent['conversation_id'],sent['message_id'])
    followups=row.get('followups') or {}
    actions=[a.get('tool') for a in followups.get('actions',[])]
    print(json.dumps(dict(kind='ask',status=row['status'],layout=row.get('layout'),actions=actions,
        chips=len(followups.get('chips',[])))),flush=True)
    ok=row['status']=='completed' and row.get('layout')=='split' and bool(actions or followups.get('chips'))
    print(json.dumps(dict(kind='followups',status='PASS' if ok else 'FAIL')),flush=True)
    if not ok:raise SystemExit(3)

def plan2d():
    # A dated plan on the v2 route. Day-by-day sights come back as incomplete fixed items, so the trip is saved only for an
    # account on the CJ_LIO_FIXED_PARTIAL_SAVE list (#2212, #2510), or for every account when the list is `all` (Hong Kong
    # since S17 step 0b); other accounts get a question and no trip.
    # The start date is one week ahead in Beijing time (#2510): the fixed 「12月5日」 became 2027-12-05 after that day, the
    # model wrote 2026 and the intake refused it (12-07 20:58Z, LIO_INTAKE_REJECTED code=date_notation), so no trip.
    from datetime import timedelta
    start=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=7)).date()
    sent=send('帮我规划一个北京2天的行程，%d月%d日出发，1个人：第一天故宫和景山，第二天颐和园。'%(start.month,start.day),None)
    conversation=sent['conversation_id']
    plan=settle(conversation,sent['message_id'])
    trip=plan.get('trip')
    print(json.dumps(dict(kind='plan_v2_dated',status=plan['status'],answer_chars=len(plan['answer']),
        trip=keys(trip),trip_state=trip.get('state') if isinstance(trip,dict) else None)),flush=True)
    saved=plan['status']=='completed' and isinstance(trip,dict)
    # Read the saved trip back on its own v2 route (LIO-trip-history.2), as plan3 does on v3. Structure only: version,
    # whether current is the same trip, day count.
    history=get('/v2/lio/trip',dict(conversation_id=conversation)) if saved else None
    current=history.get('current') if isinstance(history,dict) else None
    days=current.get('days') if isinstance(current,dict) else None
    same=isinstance(current,dict) and bool(trip.get('trip_id')) and current.get('trip_id')==trip.get('trip_id')
    read=(isinstance(history,dict) and history.get('version')=='LIO-trip-history.2' and same
          and isinstance(days,list) and len(days)>0)
    # How many of the three asked sights are on the saved card (0-3): a count, never a label. Reported, not judged:
    # the partial save may keep only some of them (#2510).
    labels=[str(item.get('label') or '') for day in (days if isinstance(days,list) else []) if isinstance(day,dict)
            for item in (day.get('items') if isinstance(day.get('items'),list) else []) if isinstance(item,dict)]
    sights=sum(any(name in label for label in labels) for name in ('故宫','景山','颐和园'))
    print(json.dumps(dict(kind='trip_save',status='PASS' if saved and read else 'FAIL',trip_saved=saved,trip_read=read,
        version=history.get('version') if isinstance(history,dict) else None,current=keys(current),same_trip=same,
        days=len(days) if isinstance(days,list) else None,sights=sights)),flush=True)
    if not (saved and read):raise SystemExit(3)

def late(route,body=None,query=None):
    # One request for memplan's cleanup, which must still run when the plan used up the window: settle gives up with
    # 40 s left and post() wants 60, so this asks only that one short request fits before the deadline.
    assert left()>8,'no time left for the memory cleanup'
    if query is not None:route+='?'+urlencode(query)
    return request(packet['credential'],route,document=body,timeout=max(5,min(25,left()-3)))[0]

def memories(read=None):
    # Every memory of the seat on /v2/memories (all states, item_id order; paged by the last item_id).
    read=read or get
    items,after=[],None
    for _ in range(20):
        query=dict(limit=100)
        if after is not None:query['after']=after
        page=read('/v2/memories',query)['items']
        items+=page
        if len(page)<100:return items
        after=page[-1]['command']['item_id']
    raise AssertionError('more than 2000 memories')

def memplan():
    # s-step68 step 3 spot check of M-5 (CJ_LIO_PLAN_MEMORY=on): with a remembered slow travel pace, an undated v2 plan
    # (a discussion reply: not saved, by design) should say in one sentence that it follows that preference. A spot check,
    # not a proof: the model may still leave it unsaid. Only counts and booleans are printed, never a memory or the answer.
    # The seat's memories end as they began: a slow pace memory it already had is only read; one this check adds is paused
    # right after the plan, even when the plan used up the window (late()), and the line says so. It is paused, not deleted:
    # deleting on Hong Kong needs approval; each run that adds one leaves one more disabled pace memory on @88.
    # No health or religion memory is ever written: that check runs only when the seat already holds such an active memory
    # (counted with the server's own `sensitive`), and then asks that the answer match none of the server's sensitive words
    # (the whole rule, not just the held ones: a "礼拜天" in the answer fails it). mentions_pace is a keyword match that
    # common planning words (轻松, 慢慢) also satisfy; read it as "did not contradict", not as proof.
    import re
    SLOW=re.compile(r'慢节奏|轻松|悠闲|slow|relaxed|leisurely',re.I)
    SAID=re.compile(r'慢节奏|节奏(?:慢|放慢|轻松|舒缓|宽松|不紧)|轻松|悠闲|从容|不赶|慢慢|慢一点')
    from cj_api.lio_memory_preferences import sensitive   # PROGRAM runs in the worker container: the server's own rule
    def active(item):return item['status']=='active'
    before=memories()
    pace=[item for item in before if active(item) and item['command']['slot']=='travel.pace']
    held=sum(1 for item in before if active(item) and sensitive(item['command']['text']))
    origin=created=result=None;state='unchanged';answer=''
    try:
        if any(SLOW.search(item['command']['text']) for item in pace):
            origin='existing'
        elif pace:
            origin='slot_holds_another_pace'   # never overwritten: no plan is asked
        else:
            origin='created'
            created='s68-memplan-'+uuid4().hex
            post('/v2/memories',dict(version='MEMORY-manual.2',operation_id=str(uuid4()),item_id=created,subject='self',
                slot='travel.pace',kind='preference',text='我喜欢慢节奏的旅行',extent='long_term',
                occurred_at='date unknown',context=None))
            state='added'
        if origin!='slot_holds_another_pace':
            sent=send('帮我规划北京两天',None)
            row=settle(sent['conversation_id'],sent['message_id'])
            answer=row.get('answer') or ''
            result=dict(completed=row['status']=='completed',trip_saved=isinstance(row.get('trip'),dict),
                        mentions_pace=bool(SAID.search(answer)),answer_chars=len(answer))
    finally:
        if created is not None:
            def mine():
                return [item for item in memories(lambda route,query:late(route,query=query))
                        if item['command']['item_id']==created]
            try:   # the save may have landed even when its answer was lost: look for it either way
                found=mine()
                if len(found)==1 and active(found[0]):
                    try:
                        late('/v2/memory-management-actions',dict(version='MEMORY-management.2',
                            action_id='s68-memplan-'+uuid4().hex,operation='pause',item_id=created,
                            expected_version=found[0]['version'],expected_source_version=found[0]['command']['source_version']))
                    except SmokeResult:
                        pass   # an UNKNOWN pause may still have landed: the read below decides
                found=mine()
                state=('added_then_paused' if len(found)==1 and found[0]['status']=='disabled'
                       else 'not_added' if not found else 'added_not_paused')
            except (SmokeResult,AssertionError,KeyError,TypeError,ValueError):
                state='unknown_check_by_hand'   # printed below: C9 checks the seat's memories and pauses it by hand
        print(json.dumps(dict(kind='memplan_state',pace_memory=origin,seat_memory=state,sensitive_held=held)),flush=True)
    check='not_applicable' if held==0 else (None if result is None else not sensitive(answer))
    ok=(result is not None and result['completed'] and not result['trip_saved'] and result['mentions_pace']
        and check in ('not_applicable',True) and state in ('unchanged','added_then_paused'))
    print(json.dumps(dict(kind='memplan',status='PASS' if ok else 'FAIL',**(result or {}),sensitive_absent=check)),flush=True)
    if not ok:raise SystemExit(3)

def memused():
    # s-step68 step 4 (worker CJ_LIO_MEMORY_USED=on), its readback and C2's M-3 spot check at once, on @88. An undated v2
    # plan (a discussion reply: never saved) whose row, read with LIO-answer-rich.1, must name the memories the server gave
    # the model in rich.memory.used; one of them is then paused and the same row read again: its title must be gone, the
    # others stay. Only counts and booleans are printed, never an id, a title, a memory or the answer.
    # The seat's memories end as they began. A memory the seat already had active is paused for the check and resumed right
    # after it. A usable memory is an active travel.pace one that is not health or religion: the worker gives the model only
    # the slots its run policy selects (Hong Kong's policy, not in this repository), and travel.pace is the one M-5 reads.
    # When the seat has no usable memory, the slow pace memory an earlier memplan left paused is resumed
    # for the plan and paused again (only when no other pace is active); without one a new one is written as memplan does
    # and left paused. Nothing is deleted. No health or religion memory is ever written; the guard keeps such memories out
    # of `used`, checked only when the seat already holds one.
    RICH='LIO-answer-rich.1'
    from cj_api.lio_memory_preferences import sensitive   # PROGRAM runs in the worker container: the server's own rule
    def active(item):return item['status']=='active'
    def manage(operation,item_id,read):
        # Pause or resume one memory at its current version; an UNKNOWN answer may still have landed: callers read back.
        (item,)=[row for row in memories(read) if row['command']['item_id']==item_id]
        try:
            late('/v2/memory-management-actions',dict(version='MEMORY-management.2',action_id='s68-memused-'+uuid4().hex,
                operation=operation,item_id=item_id,expected_version=item['version'],
                expected_source_version=item['command']['source_version']))
        except SmokeResult:
            pass
    def after(route,query):return late(route,query=query)
    def used(conversation,message):
        # (completed, answer, the row's rich.memory.used item ids) on the v2 timeline read with rich.1
        page=get('/v2/lio/timeline',dict(conversation_id=conversation,accepts=RICH))
        (row,)=[r for r in page['messages'] if r['message_id']==message]
        rows=((row.get('rich') or {}).get('memory') or {}).get('used') or []
        return row['status']=='completed',row.get('answer') or '',[r['item_id'] for r in rows]
    before=memories()
    status={item['command']['item_id']:item['status'] for item in before}
    flagged={item['command']['item_id'] for item in before if sensitive(item['command']['text'])}
    held=sum(1 for item in before if active(item) and item['command']['item_id'] in flagged)
    pace=[item for item in before if active(item) and item['command']['slot']=='travel.pace']
    usable=[item for item in pace if item['command']['item_id'] not in flagged]
    seed=target=None;origin='none';touched=[];result=None;state='unchanged'
    try:
        if not usable:
            if pace:   # an active pace that is health or religion: never touched, never added to
                origin='slot_holds_another_pace'
            else:
                left_paused=sorted(item['command']['item_id'] for item in before if item['status']=='disabled'
                                   and item['command']['slot']=='travel.pace' and item['command']['item_id'].startswith('s68-memplan-'))
                if left_paused:
                    origin='resumed';seed=left_paused[-1];touched.append(seed)
                    manage('resume',seed,get)
                else:
                    origin='created';seed='s68-memused-'+uuid4().hex;touched.append(seed)
                    post('/v2/memories',dict(version='MEMORY-manual.2',operation_id=str(uuid4()),item_id=seed,subject='self',
                        slot='travel.pace',kind='preference',text='我喜欢慢节奏的旅行',extent='long_term',
                        occurred_at='date unknown',context=None))
                if [row['status'] for row in memories() if row['command']['item_id']==seed]!=['active']:
                    raise AssertionError('the seed memory is not active')
        if origin!='slot_holds_another_pace':
            sent=send('帮我规划北京两天',None)
            settle(sent['conversation_id'],sent['message_id'])
            done,answer,first=used(sent['conversation_id'],sent['message_id'])
            result=dict(completed=done,answer_chars=len(answer),used_before=len(first),
                        sensitive_in_used=('not_applicable' if held==0 else sum(1 for i in first if i in flagged)))
            plain=[i for i in first if i not in flagged]   # a health or religion memory is never the one paused
            if plain:
                target=seed if seed in plain else plain[0]
                if target not in touched:touched.append(target)
                if target!=seed:status.setdefault(target,'active')   # in `used`, so active now, even if it came after the first read
                manage('pause',target,after)
                _,_,second=used(sent['conversation_id'],sent['message_id'])
                result.update(target_gone=target not in second,used_after=len(second),
                              others_kept=[i for i in first if i!=target]==[i for i in second if i!=target])
    finally:
        if touched:
            # Back to how the run found each memory it touched; the one it wrote (seed `created`) ends paused, or absent
            # when the write never landed. A refused or lost answer is settled by the read that follows it.
            want={i:status.get(i,'disabled') for i in touched}   # a seed: as it was (resumed) or paused (created)
            try:
                for item_id in touched:
                    now={row['command']['item_id']:row['status'] for row in memories(after)}.get(item_id)
                    if now in ('active','disabled') and now!=want[item_id]:
                        manage('resume' if want[item_id]=='active' else 'pause',item_id,after)
                final={row['command']['item_id']:row['status'] for row in memories(after)}
                back=all(final.get(i)==want[i] or (i==seed and origin=='created' and i not in final) for i in touched)
                # a write whose answer was refused or lost and that is not there now may still land later: say so
                state=('not_restored' if not back else 'created_not_found' if origin=='created' and seed not in final
                       else 'created_then_paused' if origin=='created' else 'restored')
            except (SmokeResult,AssertionError,KeyError,TypeError,ValueError):
                state='unknown_check_by_hand'   # printed below: C9 checks the seat's memories by hand
        print(json.dumps(dict(kind='memused_state',seed=origin,target=('none' if target is None else 'seed' if target==seed
                              else 'existing'),seat_memory=state,sensitive_held=held)),flush=True)
    ok=(result is not None and result['completed'] and result['used_before']>=1 and result.get('target_gone') is True
        and result.get('used_after')==result['used_before']-1 and result.get('others_kept') is True
        and result['sensitive_in_used'] in ('not_applicable',0) and state in ('unchanged','restored','created_then_paused'))
    print(json.dumps(dict(kind='memused',status='PASS' if ok else 'FAIL',**(result or {}))),flush=True)
    if not ok:raise SystemExit(3)

def plan3(text='帮我规划一个北京2天的行程：第一天故宫和景山，第二天颐和园。'):
    # The calendar route (LIO-message.3 / v3 timeline): the plan is saved to the trip there. The release gate judges the trip
    # save here. The App still sends LIO-message.2 (v2); 61 keeps it there and the move to this route is #2513 (#2510).
    sent=send(text,None,3)
    conversation=sent['conversation_id']
    plan=settle(conversation,sent['message_id'],3)
    trip=plan.get('trip')
    print(json.dumps(dict(kind='plan_v3',status=plan['status'],failure=plan.get('failure'),answer_chars=len(plan['answer']),
        trip=keys(trip),trip_state=trip.get('state') if isinstance(trip,dict) else None)),flush=True)
    # 12-02 P0 diagnosis: field names of the v3 row and the kinds of any effect-like lists, never values.
    effects={k:sorted({e.get('kind') or e.get('type') or '?' for e in v if isinstance(e,dict)})
             for k,v in plan.items() if 'effect' in k and isinstance(v,list)}
    print(json.dumps(dict(kind='plan_v3_shape',message_id=sent['message_id'],row_keys=keys(plan),effects=effects,
        trip_id=bool(isinstance(trip,dict) and trip.get('trip_id')))),flush=True)
    saved=plan['status']=='completed' and isinstance(trip,dict)
    # #1726 readback: the saved plan is read back on its own route (the App's calendar history), not only from the
    # timeline row that announced it. Structure only: version, whether current is the same trip, day count.
    history=get('/v3/lio/trip',dict(conversation_id=conversation)) if saved else None
    current=history.get('current') if isinstance(history,dict) else None
    days=current.get('days') if isinstance(current,dict) else None
    same=isinstance(current,dict) and bool(trip.get('trip_id')) and current.get('trip_id')==trip.get('trip_id')
    read=(isinstance(history,dict) and history.get('version')=='LIO-trip-history.3' and same
          and isinstance(days,list) and len(days)>0)
    print(json.dumps(dict(kind='trip_readback',version=history.get('version') if isinstance(history,dict) else None,
        current=keys(current),same_trip=same,days=len(days) if isinstance(days,list) else None)),flush=True)
    print(json.dumps(dict(kind='plan3',status='PASS' if saved and read else 'FAIL',trip_saved=saved,trip_read=read)),flush=True)
    if not (saved and read):raise SystemExit(3)
    return conversation   # plan3status reads this conversation's status next; never printed

def lio():
    # v2 route. An undated plan on v2 is a plan_preview (text only, never saved, by design), so until the App moves to the
    # calendar route (#2513) this smoke's trip_saved, and the FAIL / exit 3 it brings, is not a release judgement: judge the
    # followup_question row only, and use plan3 / plan3plain for the trip save (README, #2510).
    sent=send('帮我规划一个北京2天的行程：第一天故宫和景山，第二天颐和园。',None)
    conversation=sent['conversation_id']
    plan=settle(conversation,sent['message_id'])
    trip=plan.get('trip')
    print(json.dumps(dict(kind='plan',status=plan['status'],failure=plan.get('failure'),answer_chars=len(plan['answer']),
        trip=keys(trip),trip_state=(trip or {}).get('state') if isinstance(trip,dict) else None,
        layout=plan.get('layout'),followups=keys(plan.get('followups')))),flush=True)
    history=get('/v2/lio/trip',dict(conversation_id=conversation))
    versions=history.get('versions') if isinstance(history,dict) else None
    print(json.dumps(dict(kind='trip_history',keys=keys(history),versions=len(versions) if isinstance(versions,list) else None)),flush=True)
    sent=send('故宫需要提前预约吗？',conversation)
    ask=settle(conversation,sent['message_id'])
    followups=ask.get('followups') or {}
    print(json.dumps(dict(kind='followup_question',status=ask['status'],layout=ask.get('layout'),trip=keys(ask.get('trip')),
        followups=keys(ask.get('followups')),actions=len(followups.get('actions',[])),chips=len(followups.get('chips',[])))),flush=True)
    saved=plan['status']=='completed' and isinstance(trip,dict)
    asked=ask['status']=='completed' and bool(followups.get('actions') or followups.get('chips'))
    print(json.dumps(dict(kind='lio',status='PASS' if saved and asked else 'FAIL',trip_saved=saved,followups=asked)),flush=True)
    if not (saved and asked):raise SystemExit(3)

def status(own=None):
    # #2230: the signed-in checks of LIO-timeline-status.1 (deploy/hk/lio_status_smoke.py: own 200 with the contract
    # fields and no-store, another account's conversation 400, a burst 429 quota), with this seat's credential; about
    # 85 read-only GETs, no message. Each check line holds status codes, field names and types only.
    # `own` (plan3status) is the conversation plan3 just planned in. Every smoke starts a new conversation, so the seat's
    # default conversation stays empty (the contract answers null) and the probe's own_explicit has nothing to read: the
    # planned conversation is read first (own_planned, before the burst empties the bucket), and only that one probe
    # failure, "no conversation yet", is excused. Works with the probe module of any image from 12-02 on.
    def show(line):print(json.dumps(dict(kind='status_check',line=line)),flush=True)
    try:
        from deploy.hk import lio_status_smoke as probe   # in images from 12-02 (cbd2cd11) on
        from deploy.hk.server_smoke import ORIGIN
        assert left()>120,'too little of the window left for the status smoke'
        get=probe.http_get(ORIGIN)
        planned=True
        if own is not None:
            code,body,headers=get('?conversation_id='+own,packet['credential'])
            value=probe._json(body)
            same=isinstance(value,dict) and value.get('conversation_id')==own
            planned=probe._own_ok(code,body,headers) and same
            show(' '.join(['PASS' if planned else 'FAIL','own_planned','status='+json.dumps(code),
                           'shape='+json.dumps(probe._shape(value),sort_keys=True,separators=(',',':')),
                           'same_conversation='+json.dumps(same)]))
        lines=[]
        def out(line):
            lines.append(line)
            show(line)
        ok=probe.run(get,packet['credential'],packet['foreign'],out=out)
        if own is not None and not ok:
            rest=[line for line in lines if not (line.startswith('FAIL own_explicit ') and 'no conversation yet' in line)]
            ok=len(rest)==len(lines)-1 and all(line.startswith('PASS ') for line in rest)
        ok=ok and planned
    except Exception as error:   # network or protocol: its type only (a message could carry the request path)
        print(json.dumps(dict(kind='status',status='FAIL',reason=type(error).__name__)),flush=True)
        raise SystemExit(2) from None
    print(json.dumps(dict(kind='status',status='PASS' if ok else 'FAIL')),flush=True)
    if not ok:raise SystemExit(3)

def timeline_raw(query):
    # One GET of the v2 timeline exactly as the server sent it: (status, bytes). An error status is a value, not an
    # exception, and a redirect is not followed (its status is returned). Only the transport failing raises.
    from http.client import HTTPException
    from urllib.error import HTTPError
    from urllib.request import Request,build_opener
    from deploy.hk.server_smoke import ORIGIN,NoRedirect   # in every image that has request()
    assert left()>20
    headers={'Authorization':'Bearer '+packet['credential'],'Accept':'application/json'}
    try:
        with build_opener(NoRedirect()).open(Request(ORIGIN+'/v2/lio/timeline'+query,headers=headers),timeout=25) as response:
            raw=response.read(4_500_001)
            if response.length:raise HTTPException('short or oversized body')   # bytes still owed by Content-Length
            return response.status,raw
    except HTTPError as error:
        code=error.code
        error.close()
        return code,b''
    except (OSError,HTTPException):   # timeouts, resets, URLError; a short body (IncompleteRead) is not an OSError
        raise SmokeResult('FAIL','transport_unavailable') from None

def has_key(value,name):
    if isinstance(value,dict):return name in value or any(has_key(item,name) for item in value.values())
    if isinstance(value,list):return any(has_key(item,name) for item in value)
    return False

def rich(phase):
    # s-step68 step 2 (api: CJ_LIO_ANSWER_RICH=on and CJ_LIO_TRIP_AUTOSAVE unset). richpre runs before the switch,
    # richpost after it. The plain read (no accepts, no conversation_id: the seat's default conversation) is kept only as
    # sha256 and length; post must read the same bytes. Both phases check the accepts answers and that the rich.1 page
    # has no trip_receipt key at any depth (a key, not the words: an answer may mention them). Nothing else is printed.
    RICH='LIO-answer-rich.1'
    def plain():
        code,body=timeline_raw('')
        value=json.loads(body) if code==200 else None
        return code,body,(value.get('messages') if isinstance(value,dict) else None)
    code,body,rows=plain()
    seeded=False
    if phase=='pre' and code==200 and rows==[]:
        # Every smoke opens a new conversation, so the default one is empty: one ordinary question (neither conversation
        # field: LIO-CONVERSATIONS-V2 sends it to the default conversation) gives it a row to compare. One Lio answer.
        sent=post('/v2/lio/messages',dict(version='LIO-message.2',message_id=str(uuid4()),text='外国游客怎么用支付宝',locale='zh'))
        settle(sent['conversation_id'],sent['message_id'])
        seeded=True
        code,body,rows=plain()
    stable=None
    if phase=='pre':
        # A row's `memory` part is read from the memory jobs, which may still be writing just after the answer settled:
        # keep the digest only if a second read 15 s later gives the same bytes (post has nothing left to wait for).
        time.sleep(15)
        again,second,_=plain()
        stable=code==200 and again==200 and second==body
    memory=sum(1 for row in rows if isinstance(row,dict) and row.get('memory') is not None) if isinstance(rows,list) else None
    settled=(isinstance(rows,list) and len(rows)>0
             and all(isinstance(row,dict) and row.get('status') in ('completed','failed') for row in rows))
    codes={}
    for name,query in (('rich.1',[('accepts',RICH)]),('rich.2',[('accepts','LIO-answer-rich.2')]),
                       ('comma',[('accepts','LIO-answer-followups.1,'+RICH)]),('repeated',[('accepts',RICH),('accepts',RICH)])):
        codes[name],raw=timeline_raw('?'+urlencode(query))
        if name=='rich.1':rich_raw=raw
    accepted=codes=={'rich.1':200,'rich.2':400,'comma':400,'repeated':400}
    print(json.dumps(dict(kind='rich_accepts',status='PASS' if accepted else 'FAIL',codes=codes)),flush=True)
    value=json.loads(rich_raw) if codes['rich.1']==200 else None
    messages=value.get('messages') if isinstance(value,dict) else None
    receipt=not isinstance(messages,list) or has_key(value,'trip_receipt')
    with_rich=sum(1 for row in messages if isinstance(row,dict) and 'rich' in row) if isinstance(messages,list) else None
    print(json.dumps(dict(kind='rich_receipt',status='FAIL' if receipt else 'PASS',trip_receipt=receipt,
                          rows_with_rich=with_rich)),flush=True)
    digest=dict(sha256=sha256(body).hexdigest(),bytes=len(body))
    count=len(rows) if isinstance(rows,list) else None
    if phase=='pre':
        ok=code==200 and settled and stable and accepted and not receipt
        print(json.dumps(dict(kind='rich_pre',status='PASS' if ok else 'FAIL',seeded=seeded,stable=stable,rows=count,
                              rows_with_memory=memory,**digest)),flush=True)
    else:
        same=code==200 and digest==packet['expect']
        ok=same and accepted and not receipt
        print(json.dumps(dict(kind='rich_post',status='PASS' if ok else 'FAIL',same_bytes=same,rows=count,
                              rows_with_memory=memory,**digest)),flush=True)
    if not ok:raise SystemExit(3)

try:
    feature=packet['feature']
    if feature.startswith('rich'):feature=feature.rstrip('2345')   # richpre2..5, richpost2..5: another attempt, same phase
    dict(lio=lio,plan3=plan3,ask=ask,plan2d=plan2d,status=lambda:status(plan3() if packet.get('plan_first') else None),
         richpre=lambda:rich('pre'),richpost=lambda:rich('post'),
         plan3plain=lambda:plan3('帮我规划北京三天，节奏轻松一点。'),memplan=memplan,memused=memused)[feature]()
except SmokeResult as error:
    print(json.dumps(dict(kind=packet['feature'],status=error.status,reason=error.reason)),flush=True)
    raise SystemExit(1) from None
except (AssertionError,KeyError,TypeError,ValueError) as error:
    print(json.dumps(dict(kind=packet['feature'],status='FAIL',reason='response_structure',detail=str(error)[:80])),flush=True)
    raise SystemExit(2) from None
"""


def pre_digest(raw):
    """The sha256 and length richpre kept, from the last line of its private evidence file; only a PASS line counts."""
    last=json.loads(raw.decode('utf-8').splitlines()[-1])
    if not (last['kind']=='rich_pre' and last['status']=='PASS'):
        raise ValueError('richpre did not pass')
    if not (type(last['sha256']) is str and re.fullmatch(r'[0-9a-f]{64}',last['sha256'])
            and type(last['bytes']) is int and last['bytes']>0):
        raise ValueError('richpre digest malformed')
    return dict(sha256=last['sha256'],bytes=last['bytes'])


def latest_pre(state,run):
    """The evidence file of the last richpre attempt of this run (richpre, then richpre2..5); it alone counts. An attempt
    that started (intent written) but left no output stops here rather than falling back to an earlier pre."""
    names=[run+'-s60lio12-richpre'+n for n in ('','2','3','4','5')]
    started=[name for name in names if (state/(name+'-intent.json')).exists() or (state/(name+'.stdout')).exists()]
    if not started:
        raise ValueError('no richpre for this run')
    path=state/(started[-1]+'.stdout')
    if not path.exists():
        raise ValueError('the last richpre attempt left no output')
    return path


def no_pre_after_post(state,run):
    """richpre after any richpost of the run would read bytes from after the switch (post would compare after with after)."""
    for n in ('','2','3','4','5'):
        name=run+'-s60lio12-richpost'+n
        if (state/(name+'-intent.json')).exists() or (state/(name+'.stdout')).exists():
            raise ValueError('richpost already ran for this run')


def main():
    run,feature,*rest=sys.argv[1:]
    # #2230 plan3status: plan3, then status on the conversation it planned in (same single foreign argument as status).
    plan_first=feature=='plan3status'
    if plan_first:feature='status'
    # s-step68 step 2: richpre (before the api switch) and richpost (after it) take no argument, like plan3; they pass the
    # unchanged checks below as plan3 and get their own name right after them. Evidence names are used once, so a failed
    # attempt is run again as richpre2..5 / richpost2..5 with the same $R.
    rich=feature if re.fullmatch(r'rich(pre|post)[2-5]?',feature) else None
    if rich:feature='plan3'
    assert re.fullmatch(r'b-smoke-20261118-[3-9][0-9]',run) and feature in ('lio','plan3','ask','plan2d','plan3plain','status','memplan','memused')
    # status (#2230) takes one more argument: another account's conversation identifier (expected 400), never printed.
    assert len(rest)==(feature=='status') and all(re.fullmatch(r'lio-dialogue-[0-9a-f]{32}',value) for value in rest)
    extra=dict(foreign=rest[0]) if rest else {}
    if plan_first:extra['plan_first']=True
    if rich:feature=rich
    quick=runpy.run_path(str(CODE / 's-build52-quick.py'))
    private=quick['private']
    # richpost compares with what the last richpre of the same run kept (read before logging in: no passing pre, no post)
    if feature.startswith('richpost'):extra['expect']=pre_digest(private(latest_pre(STATE,run)))
    if feature.startswith('richpre'):no_pre_after_post(STATE,run)
    auth=runpy.run_path(str(quick['ORIGINAL']))
    ops=runpy.run_path(str(quick['OPERATOR']))
    gate=json.loads(private(STATE/(run+'-forward-gate.json')))
    source,image=gate['source'],gate['image_id']
    assert any(review['pr_number'] in (1440,1443) for review in (gate,*gate['related_reviews']))
    assert json.loads(private(STATE/(run+'-batch-chat-verdict.json')))['status']=='PASS'
    assert json.loads(private(STATE/(run+'-smoke-restore.stdout')))==dict(kind='budget_restore',status='PASS')
    login=auth['login']
    old=login.__globals__['LOGIN']
    anchor="invite_code=packet['code']))"
    assert old.count('configured_plugin_subjects')==2 and old.count(anchor)==1
    login.__globals__['LOGIN']=old.replace('configured_plugin_subjects','configured_translation_subjects').replace(
        anchor,"invite_code=packet['code'], consent=True))")
    now=datetime.now(timezone.utc)
    envelope=dict(source=source,image=image,starts_at=now.isoformat(),
                  ends_at=(now+timedelta(minutes=9)).isoformat())
    grant=login(auth['SAMPLES']/'group-g2c.invite',envelope,ops,expected_member=True)
    name=run+'-s60lio12-'+('plan3status' if plan_first else feature)
    ops['save'](STATE/(name+'-intent.json'),compact(envelope))
    output=ops['captured'](['flock','-n',ops['LOCK'],'python3','-I','-B','-c',auth['ROLES'],source,image,PROGRAM],
                           compact(dict(feature=feature,ends_at=envelope['ends_at'],**extra,**grant)),name=name,timeout=560)
    for line in output.stdout.splitlines():
        print(json.dumps(json.loads(line),ensure_ascii=False))
    return output.returncode


if __name__=='__main__':
    raise SystemExit(main())
