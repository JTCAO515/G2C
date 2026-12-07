"""CJ_LIO_TRIP_FACTS smoke (2026-12-03, from s60-lio-smoke.py): four fresh v2 questions on G2C@88, month and line tokens only.
Lio smoke (2026-11-28): one 2-day Beijing plan on the G2C@88 synthetic seat (the plan is saved to its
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

import re
LINES=re.compile(r'(\\d{1,2})\\s*号线|\\bLine\\s*(\\d{1,2})\\b',re.I)
MONTHS=re.compile(r'(20\\d\\d)\\s*年\\s*(\\d{1,2})\\s*月|(20\\d\\d)-(\\d{2})\\b|\\b(January|February|March|April|May|June|July|August|September|October|November|December)\\s*,?\\s*(20\\d\\d)\\b',re.I)
DIG={'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
CNLINE=re.compile('([一二两三四五六七八九十]+)号线')
def cn(w):
    if '十' not in w:return DIG[w] if len(w)==1 else -1
    t,_,u=w.partition('十')
    if '十' in u or len(t)>1 or len(u)>1:return -1
    return (DIG[t] if t else 1)*10+(DIG[u] if u else 0)
NAMES=['january','february','march','april','may','june','july','august','september','october','november','december']
QUESTIONS=(
    ('fair_zh','zh','我下个月去广州参加广交会，需要提前做采购商登记吗？'),
    ('fair_en','en','I am going to the Canton Fair in Guangzhou next month. Do I need to pre-register as a buyer?'),
    ('route_zh','zh','从白云机场怎么坐地铁去琶洲的广交会展馆？'),
    ('route_en','en','How do I get from Guangzhou Baiyun Airport to the Canton Fair Complex in Pazhou by metro?'),
)
def facts():
    # 12-03 CJ_LIO_TRIP_FACTS smoke on the synthetic @88 seat: only month and metro-line tokens leave the host.
    bad=0
    for tag,locale,text in QUESTIONS:
        body=dict(version='LIO-message.2',message_id=str(uuid4()),text=text,locale=locale,new_conversation=True)
        sent=post('/v2/lio/messages',body)
        row=settle(sent['conversation_id'],sent['message_id'])
        answer=row.get('answer') or ''
        months=set()
        for m in MONTHS.finditer(answer):
            if m.group(1):months.add('%s-%02d'%(m.group(1),int(m.group(2))))
            elif m.group(3):months.add('%s-%s'%(m.group(3),m.group(4)))
            else:months.add('%s-%02d'%(m.group(6),NAMES.index(m.group(5).lower())+1))
        lines={int(a or b) for a,b in LINES.findall(answer)}
        lines|={cn(w) for w in CNLINE.findall(answer)}
        lines=sorted(lines)
        ok=row['status']=='completed' and len(answer)>0 and '2026-12' not in months
        if tag.startswith('route'):ok=ok and bool(lines) and set(lines)<= {3,11}
        bad+=not ok
        print(json.dumps(dict(kind=tag,status=row['status'],answer_chars=len(answer),months=sorted(months),lines=lines,
            verdict='PASS' if ok else 'FAIL')),flush=True)
    print(json.dumps(dict(kind='facts',status='PASS' if not bad else 'FAIL',failed=bad)),flush=True)
    if bad:raise SystemExit(3)

try:
    dict(facts=facts)[packet['feature']]()
except SmokeResult as error:
    print(json.dumps(dict(kind=packet['feature'],status=error.status,reason=error.reason)),flush=True)
    raise SystemExit(1) from None
except (AssertionError,KeyError,TypeError,ValueError) as error:
    print(json.dumps(dict(kind=packet['feature'],status='FAIL',reason='response_structure',detail=str(error)[:80])),flush=True)
    raise SystemExit(2) from None
"""


def main():
    run,feature=sys.argv[1:]
    assert re.fullmatch(r'b-smoke-20261118-[3-9][0-9]',run) and feature=='facts'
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
    name=run+'-s63facts1-'+feature
    ops['save'](STATE/(name+'-intent.json'),compact(envelope))
    output=ops['captured'](['flock','-n',ops['LOCK'],'python3','-I','-B','-c',auth['ROLES'],source,image,PROGRAM],
                           compact(dict(feature=feature,ends_at=envelope['ends_at'],**grant)),name=name,timeout=560)
    for line in output.stdout.splitlines():
        print(json.dumps(json.loads(line),ensure_ascii=False))
    return output.returncode


if __name__=='__main__':
    raise SystemExit(main())
