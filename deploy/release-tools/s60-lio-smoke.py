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
    # account on the CJ_LIO_FIXED_PARTIAL_SAVE list (#2212, #2510); other accounts get a question and no trip.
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
    print(json.dumps(dict(kind='trip_save',status='PASS' if saved and read else 'FAIL',trip_saved=saved,trip_read=read,
        version=history.get('version') if isinstance(history,dict) else None,current=keys(current),same_trip=same,
        days=len(days) if isinstance(days,list) else None)),flush=True)
    if not (saved and read):raise SystemExit(3)

def plan3(text='帮我规划一个北京2天的行程：第一天故宫和景山，第二天颐和园。'):
    # The calendar route (LIO-message.3 / v3 timeline): the plan is saved to the trip there. The release gate judges the trip
    # save here. The App still sends LIO-message.2 (v2) until #2510 fix A ships.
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
    # v2 route. An undated plan on v2 is a plan_preview (text only, never saved, by design), so until #2510 fix A ships
    # this smoke's trip_saved is not a release judgement; use plan3 for the trip save.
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

try:
    dict(lio=lio,plan3=plan3,ask=ask,plan2d=plan2d,status=lambda:status(plan3() if packet.get('plan_first') else None),
         plan3plain=lambda:plan3('帮我规划北京三天，节奏轻松一点。'))[packet['feature']]()
except SmokeResult as error:
    print(json.dumps(dict(kind=packet['feature'],status=error.status,reason=error.reason)),flush=True)
    raise SystemExit(1) from None
except (AssertionError,KeyError,TypeError,ValueError) as error:
    print(json.dumps(dict(kind=packet['feature'],status='FAIL',reason='response_structure',detail=str(error)[:80])),flush=True)
    raise SystemExit(2) from None
"""


def main():
    run,feature,*rest=sys.argv[1:]
    # #2230 plan3status: plan3, then status on the conversation it planned in (same single foreign argument as status).
    plan_first=feature=='plan3status'
    if plan_first:feature='status'
    assert re.fullmatch(r'b-smoke-20261118-[3-9][0-9]',run) and feature in ('lio','plan3','ask','plan2d','plan3plain','status')
    # status (#2230) takes one more argument: another account's conversation identifier (expected 400), never printed.
    assert len(rest)==(feature=='status') and all(re.fullmatch(r'lio-dialogue-[0-9a-f]{32}',value) for value in rest)
    extra=dict(foreign=rest[0]) if rest else {}
    if plan_first:extra['plan_first']=True
    quick=runpy.run_path(str(CODE / 's-build52-quick.py'))
    private=quick['private']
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
