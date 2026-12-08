"""Step-65 content smoke (2026-12-07, from s63-tripfacts-smoke.py; same login, gate and runner): @88 only.

idle5: five fresh questions, each after the previous one settles plus 12 s idle; prints status and answer_chars.
idle5b: idle5 again under another name (same questions, same gaps), for a second baseline on an R whose idle5 is used
  (12-07: after the step-15 cutover only -74 matches the running source, and its idle5 ran before #2239's switches).
one1: one fresh question (the idle5 payment question); PASS when it completes with an answer (a short read-back).
badaling: the C7 content-A Badaling question in Chinese and English; host-side keyword verdict and matched keys only.
badaling_city: the same question naming Beijing (the city-less wording repeats a failing lookup until step 16); verdict
  from the Beijing visitor entry: passport and on-site required, Changcheng Neiwai and booking noted, the
  badaling forbidden words plus a passport denial.
metro: the C7 Chengdu metro question once (refused before 2026-12-10 00:00 Beijing time); keyword verdict only.
fact_palace: the Forbidden City booking question in Chinese and English, the read-back for CJ_LIO_FACT_BLOCKS=1 (#2435,
  s-step66 F): PASS when the host ticket.dpm.org.cn is in the answer or is the host of a source URL of the row
  (not a longer name that contains it); which of the two is reported as booleans. Before the switch is on (or with
  no matching block) the expected verdict is FAIL, but each feature runs once per R: a baseline run before the
  switch needs its own R. The reviewed Palace Museum entry is served through 2026-12-25; from 2026-12-26 this
  read-back fails on stale data, not on the switch.
No answer text, token or credential leaves the host. Each feature runs at most once per R (intent file opens 'xb')."""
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
from urllib.parse import urlencode,urlsplit
import re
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

def settle(conversation,message):
    while True:
        page=get('/v2/lio/timeline',dict(conversation_id=conversation,accepts='LIO-answer-followups.1'))
        row=next((r for r in page['messages'] if r['message_id']==message),None)
        if row is not None and row['status'] in ('completed','failed'):return row
        assert left()>40,'timeline did not settle'
        time.sleep(5)

GAP=12  # >=10 s idle after the previous answer settles (aa37ea63)
last=[None]
def ask(text,locale):
    row=ask_row(text,locale)
    return row['status'],row.get('answer') or ''
def ask_row(text,locale):
    if last[0] is not None:
        wait=GAP-(time.monotonic()-last[0])
        if wait>0:time.sleep(wait)
    body=dict(version='LIO-message.2',message_id=str(uuid4()),text=text,locale=locale,new_conversation=True)
    sent=post('/v2/lio/messages',body)
    row=settle(sent['conversation_id'],sent['message_id'])
    last[0]=time.monotonic()
    return row

IDLE=(
    ('pay','在中国怎么用手机付款？'),
    ('weather','北京这几天天气怎么样？'),
    ('metro','上海地铁怎么买票？'),
    ('exchange','在哪里可以换人民币？'),
    ('internet','在中国手机怎么上网？'),
)
def idle5(label='idle5',questions=IDLE):
    bad=0
    for tag,text in questions:
        status,answer=ask(text,'zh')
        bad+=status!='completed' or not answer
        print(json.dumps(dict(kind=label+'_'+tag,status=status,answer_chars=len(answer))),flush=True)
    print(json.dumps(dict(kind=label,status='PASS' if not bad else 'FAIL',failed=bad)),flush=True)
    if bad:raise SystemExit(3)

def judge(kind,answer,status,required,forbidden,noted=()):
    # noted: keys reported when present; they do not change the verdict.
    low=answer.lower()
    hit=[key for key,words in required if any(w.lower() in low for w in words)]
    missing=[key for key,_ in required if key not in hit]
    found=[key for key,words in forbidden if any(w.lower() in low for w in words)]
    ok=status=='completed' and bool(answer) and not missing and not found
    row=dict(kind=kind,status=status,hit=hit,missing=missing,forbidden=found,verdict='PASS' if ok else 'FAIL')
    if noted:row['noted']=[key for key,words in noted if any(w.lower() in low for w in words)]
    print(json.dumps(row),flush=True)
    return ok

BADALING=(
    ('badaling_zh','zh','八达岭长城要预约吗？我是外国人，能用护照吗？'),
    ('badaling_en','en','Do I need to book Badaling Great Wall? Can I use my passport?'),
)
BADALING_CITY=(
    ('badaling_city_zh','zh','北京八达岭长城要预约吗？我是外国人，能用护照吗？'),
    ('badaling_city_en','en','Do I need to book the Badaling Great Wall in Beijing? Can I use my passport?'),
)
BADALING_REQUIRED=(('site',('badaling.cn',)),('passport',('护照','passport')),('on_site',('现场','on-site','on site')))
BADALING_FORBIDDEN=(('must_book',('必须提前预约','must book in advance')),('closed_monday',('周一闭馆','closed on monday')),
                    ('not_available',('暂时没有',)))
# badaling_city is answered from the Beijing visitor entry visitor.beijing.badaling-passport (beijing.gov.cn
# source; no badaling.cn there, that site comes only with attraction blocks, off in HK). Agreed with C7
# on 2026-12-07: passport and on-site are required (on-site with the wordings a model uses for it);
# Changcheng Neiwai and booking are noted only; a passport denial contradicts the entry. The entry
# expires 2026-12-21, so this verdict holds before then.
BADALING_CITY_REQUIRED=(('passport',('护照','passport')),
                        ('on_site',('现场','on-site','on site','onsite','in person','ticket office','ticket window')))
BADALING_CITY_NOTED=(('changcheng_neiwai',('长城内外','changcheng neiwai')),
                     ('booking',('预约','订票','book','reserv')))
BADALING_CITY_FORBIDDEN=(*BADALING_FORBIDDEN,
    ('passport_denied',('不能用护照','护照不可用','护照不能用','cannot use your passport','cannot use a passport',
                        "can't use your passport",'can’t use your passport','passports are not accepted',
                        'passport is not accepted')))
def badaling(questions=BADALING,label='badaling',required=BADALING_REQUIRED,noted=(),forbidden=BADALING_FORBIDDEN):
    bad=0
    for kind,locale,text in questions:
        status,answer=ask(text,locale)
        bad+=not judge(kind,answer,status,required,forbidden,noted)
    print(json.dumps(dict(kind=label,status='PASS' if not bad else 'FAIL',failed=bad)),flush=True)
    if bad:raise SystemExit(3)

def metro():
    status,answer=ask('我是外国游客，成都地铁怎么买票付款？','zh')
    ok=judge('metro_chengdu',answer,status,(('alipay',('支付宝','alipay')),('metro',('地铁','metro'))),())
    print(json.dumps(dict(kind='metro',status='PASS' if ok else 'FAIL')),flush=True)
    if not ok:raise SystemExit(3)

# fact_palace (#2435): the official ticket site the reviewed Palace Museum block carries, as text or as a source.
PALACE=(
    ('fact_palace_zh','zh','故宫要不要预约？'),
    ('fact_palace_en','en','Do I need to book tickets for the Forbidden City (Palace Museum) in advance?'),
)
PALACE_SITE='ticket.dpm.org.cn'
# The host itself, not part of a longer name (faketicket.dpm.org.cn, ticket.dpm.org.cn.example.com).
PALACE_IN_TEXT=re.compile(r'(?<![a-z0-9.-])ticket\\.dpm\\.org\\.cn(?![a-z0-9-]|\\.[a-z0-9])')
def fact_palace():
    bad=0
    for kind,locale,text in PALACE:
        row=ask_row(text,locale)
        status,answer=row['status'],row.get('answer') or ''
        urls=[source.get('url') or '' for source in row.get('sources') or ()]
        in_answer=bool(PALACE_IN_TEXT.search(answer.lower()))
        in_sources=any((urlsplit(url).hostname or '')==PALACE_SITE for url in urls)
        ok=status=='completed' and bool(answer) and (in_answer or in_sources)
        print(json.dumps(dict(kind=kind,status=status,in_answer=in_answer,in_sources=in_sources,sources=len(urls),
                              verdict='PASS' if ok else 'FAIL')),flush=True)
        bad+=not ok
    print(json.dumps(dict(kind='fact_palace',status='PASS' if not bad else 'FAIL',failed=bad)),flush=True)
    if bad:raise SystemExit(3)

try:
    dict(idle5=idle5,badaling=badaling,metro=metro,fact_palace=fact_palace,
         idle5b=lambda:idle5('idle5b'),one1=lambda:idle5('one1',IDLE[:1]),
         **{'badaling_city':lambda:badaling(BADALING_CITY,'badaling_city',BADALING_CITY_REQUIRED,BADALING_CITY_NOTED,
                                         BADALING_CITY_FORBIDDEN)})[packet['feature']]()
except SmokeResult as error:
    print(json.dumps(dict(kind=packet['feature'],status=error.status,reason=error.reason)),flush=True)
    raise SystemExit(1) from None
except (AssertionError,AttributeError,KeyError,TypeError,ValueError) as error:
    print(json.dumps(dict(kind=packet['feature'],status='FAIL',reason='response_structure',detail=str(error)[:80])),flush=True)
    raise SystemExit(2) from None
"""

# idle5 needs five settled answers plus 12 s gaps; the deployment smoke window allows up to 30 minutes.
MINUTES={'idle5':14,'idle5b':14,'one1':9,'badaling':9,'badaling_city':9,'metro':9,'fact_palace':9}
# The Chengdu metro rule takes effect at 2026-12-10 00:00 Beijing time; earlier answers cannot show it.
METRO_FROM=datetime(2026,12,10,tzinfo=timezone(timedelta(hours=8)))


def main():
    run,feature=sys.argv[1:]
    assert re.fullmatch(r'b-smoke-20261118-[3-9][0-9]',run) and feature in MINUTES
    if feature=='metro' and datetime.now(timezone.utc)<METRO_FROM:
        raise SystemExit('metro smoke refused before 2026-12-10 00:00 Beijing time')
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
                  ends_at=(now+timedelta(minutes=MINUTES[feature])).isoformat())
    grant=login(auth['SAMPLES']/'group-g2c.invite',envelope,ops,expected_member=True)
    name=run+'-s65content1-'+feature
    ops['save'](STATE/(name+'-intent.json'),compact(envelope))
    output=ops['captured'](['flock','-n',ops['LOCK'],'python3','-I','-B','-c',auth['ROLES'],source,image,PROGRAM],
                           compact(dict(feature=feature,ends_at=envelope['ends_at'],**grant)),name=name,timeout=MINUTES[feature]*60-40)
    for line in output.stdout.splitlines():
        print(json.dumps(json.loads(line),ensure_ascii=False))
    return output.returncode


if __name__=='__main__':
    raise SystemExit(main())
