"""Build 55 copy: spaced taxi search (DiDi rate limit) plus English place names (locale=en).

#2536: taxi search has a per-account daily quota (taxi_tools.DAILY_LIMIT=50 per Shanghai day, route and
didi:maps_textsearch each), and every run logs in as the same @88 seat. taxi and english together now use 5 searches
(was 13), so about 10 runs fit in one day. A taxi search or link refused with exactly `429 {"error":"quota_exceeded"}` ends the
feature with status QUOTA (exit 3): not verified, run it again after 00:00 Asia/Shanghai; it is never a PASS. Any
other 429, 5xx or bad response stays FAIL.

`currency` (1b 7b, coordinator 12-09): one ECB reference-rate call (POST /v1/tools/currency/rates) as the same @88
seat. A broken formal-pool roster (CJ_SIGNIN_POOL_SUBJECTS_JSON) does not stop start-up but closes every plug-in roster
for G2C@01-99 too, so after each roster write in a 1b or top-up window this is the G2C@ read-back. The route has no
daily quota (limit=None); after the first call of a Frankfurt day the API answers from its stored snapshot, so it
costs at most one ECB fetch a day. It writes no traveller data (the API counts one plug-in call). Each evidence name is used once, so a window
that needs it again on the same R runs `currency2` ... `currency5` (same check).
"""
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
from urllib.error import HTTPError
from urllib.parse import parse_qs,urlsplit
from uuid import uuid4
from cj_api.nearby_tools import SEARCH as NEARBY, VERSION as NEAR_VERSION
from cj_api.taxi_tools import LINK, SEARCH as TAXI, VERSION as TAXI_VERSION
from cj_api.currency_tools import ROUTE as CURRENCY, VERSION as CURRENCY_VERSION
from decimal import Decimal
import deploy.hk.server_smoke as smoke
from deploy.hk.server_smoke import request,SmokeResult

packet=json.load(sys.stdin)
deadline=datetime.fromisoformat(packet['ends_at'])
refused={}
class QuotaAware:
    # #2536: keep the first bytes of a 429 body so a daily-quota refusal can be told apart. If the image's
    # server_smoke stops opening through build_opener, nothing is kept and every 429 stays FAIL.
    def __init__(self,opener):self.opener=opener
    def open(self,*args,**kwargs):
        try:return self.opener.open(*args,**kwargs)
        except HTTPError as error:
            if error.code==429:refused['body']=error.read(256)
            raise
_build_opener=smoke.build_opener
smoke.build_opener=lambda *handlers:QuotaAware(_build_opener(*handlers))
def quota_exceeded(raw):
    try:return json.loads(raw)=={'error':'quota_exceeded'}
    except (TypeError,ValueError,UnicodeError):return False
def call(route,body):
    assert (deadline-datetime.now(timezone.utc)).total_seconds()>30
    refused.clear()
    try:
        return request(packet['credential'],route,document=body,content_type='application/json',timeout=18)[0]
    except SmokeResult as error:
        if error.status=='FAIL' and error.reason=='http_429' and quota_exceeded(refused.get('body')):
            raise SmokeResult('QUOTA','quota_exceeded') from None
        raise

def taxi():
    # #2536: 3 searches (was 9). Beijing twice: the two results are the link's origin and destination. Shanghai once:
    # a city other than Beijing (rows must carry the city asked for).
    cities=(('北京市',('天安门','故宫')),
            ('上海市',('外滩',)))
    endpoints=[]
    for city,queries in cities:
        for query in queries:
            time.sleep(2)  # stay under DiDi's short-window rate limit
            value=call(TAXI,dict(version=TAXI_VERSION,city=city,query=query))
            assert value['version']==TAXI_VERSION and value['items']
            for row in value['items']:
                assert row['city']==city and row['coordinate_system']=='GCJ-02'
                assert row['name_zh'].strip()
                assert type(row['lat']) in (int,float) and type(row['lng']) in (int,float)
            if city=='北京市':
                point=value['items'][0]
                endpoints.append({k:point[k] for k in ('lat','lng','coordinate_system')})
            print(json.dumps(dict(case=query,items=len(value['items']),status='PASS'),ensure_ascii=False),flush=True)
    assert len(endpoints)==2
    value=call(LINK,dict(version=TAXI_VERSION,origin=endpoints[0],destination=endpoints[1]))
    parsed=urlsplit(value['url'])
    assert value['version']==TAXI_VERSION and parsed.scheme=='https' and parsed.hostname=='v.didi.cn'
    points=parse_qs(parsed.query)
    assert set(points)=={'slat','slng','dlat','dlng'}
    print(json.dumps(dict(kind='taxi_search_to_link',status='PASS',checks=4)),flush=True)

def english():
    # #2536: 2 searches (was 4). An English query must come back with English names. The same query again reports
    # how many English names came back and how many match the first answer (taxi_tools' English-name cache). It is
    # informational, as before: the cache lives in each API process and a repeat may reach another one.
    cases=(('广州市','Canton Tower'),)
    first={}
    for city,query in cases:
        time.sleep(2)
        value=call(TAXI,dict(version=TAXI_VERSION,city=city,query=query,locale='en'))
        assert value['version']==TAXI_VERSION and value['items']
        named=[row for row in value['items'] if 'name_en' in row]
        for row in value['items']:
            assert row['name_zh'].strip() and row['coordinate_system']=='GCJ-02'
        first.update((row['name_zh'],row['name_en']) for row in named)
        sample=named[0] if named else None
        print(json.dumps(dict(case=query,items=len(value['items']),english=len(named),
            sample_zh=None if sample is None else sample['name_zh'],
            sample_en=None if sample is None else sample['name_en'],
            sample_address_en=None if sample is None else sample.get('address_en'),
            status='PASS' if named else 'NO_ENGLISH'),ensure_ascii=False),flush=True)
        assert named
    time.sleep(2)
    again=call(TAXI,dict(version=TAXI_VERSION,city='广州市',query='Canton Tower',locale='en'))
    repeated={row['name_zh']:row['name_en'] for row in again['items'] if 'name_en' in row}
    print(json.dumps(dict(kind='english_cache_repeat',english=len(repeated),
        same=sum(first.get(name)==english for name,english in repeated.items()))),flush=True)
    print(json.dumps(dict(kind='english',status='PASS',checks=2)),flush=True)

def nearby():
    body=dict(version=NEAR_VERSION,request_id=str(uuid4()),
        center=dict(lat=39.9151,lng=116.3907,coordinate_system='WGS-84'),
        categories=['sights'],radius_m=500,sort='distance')
    result=call(NEARBY,body)
    assert result['version']==NEAR_VERSION and result['items']
    assert all(row['coordinate_system']=='GCJ-02' and row['name_zh'].strip() for row in result['items'])
    print(json.dumps(dict(kind='nearby',status='PASS',items=len(result['items']))),flush=True)

def currency():
    # The rates route has no daily quota, so even a quota_exceeded 429 is a FAIL here, never QUOTA.
    try:
        value=call(CURRENCY,dict(version=CURRENCY_VERSION))
    except SmokeResult as error:
        if error.status=='QUOTA':raise SmokeResult('FAIL','http_429') from None
        raise
    assert value['version']==CURRENCY_VERSION and value['source']=='ECB' and value['base']=='EUR'
    datetime.strptime(value['date'],'%Y-%m-%d')
    rates=value['rates']
    assert rates['EUR']=='1' and 'CNY' in rates
    assert all(type(code) is str and len(code)==3 and type(rate) is str and Decimal(rate)>0 for code,rate in rates.items())
    print(json.dumps(dict(kind='currency',status='PASS',date=value['date'],currencies=len(rates))),flush=True)

try:
    dict(taxi=taxi,nearby=nearby,english=english,currency=currency)[packet['feature']]()
except SmokeResult as error:
    print(json.dumps(dict(kind=packet['feature'],status=error.status,reason=error.reason)),flush=True)
    raise SystemExit(3 if error.status=='QUOTA' else 1) from None
except (AssertionError,KeyError,TypeError,ValueError,ArithmeticError):
    print(json.dumps(dict(kind=packet['feature'],status='FAIL',reason='response_structure')),flush=True)
    raise SystemExit(2) from None
"""


def program_feature(feature):
    """The PROGRAM function a command-line feature runs: currency2..currency5 repeat `currency` under their own
    evidence names; anything else is refused."""
    if feature not in ('taxi','nearby','english') and re.fullmatch(r'currency[2-5]?',feature) is None:
        raise ValueError('feature must be taxi, nearby, english or currency[2-5]')
    return re.sub(r'[2-5]$','',feature)


def login_code(old):
    """The quick-translation LOGIN with the translation roster check (s55 signs in through the translation roster)
    and consent. #2611 review P1-1: after `s-signin-pool-roster.py plugins` the translation roster also holds pool
    subjects, which configured_translation_subjects refuses unless it is given the pool. An image without #2565 has
    neither formal_pool nor the pool parameter (both came with 88b01d6b), so there the call keeps its one argument."""
    anchor="invite_code=packet['code']))"
    load='configured_translation_subjects(os.environ[TRANSLATION_INTERNAL_SUBJECTS])'
    imported='from deploy.hk.plugin_roster import configured_translation_subjects\n'
    assert old.count('configured_plugin_subjects')==2 and old.count(anchor)==1
    new=old.replace('configured_plugin_subjects','configured_translation_subjects').replace(
        anchor,"invite_code=packet['code'], consent=True))")
    assert new.count(load)==1 and new.count(imported)==1
    return new.replace(load,load[:-1]+',*(() if formal_pool is None else (formal_pool(),)))').replace(imported,
        imported+'try:\n from deploy.hk.plugin_roster import formal_pool\nexcept ImportError:\n formal_pool=None\n')


def main():
    run,feature=sys.argv[1:]
    assert re.fullmatch(r'b-smoke-20261118-[3-9][0-9]',run)
    kind=program_feature(feature)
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
    login.__globals__['LOGIN']=login_code(login.__globals__['LOGIN'])
    now=datetime.now(timezone.utc)
    envelope=dict(source=source,image=image,starts_at=now.isoformat(),
                  ends_at=(now+timedelta(minutes=5)).isoformat())
    grant=login(auth['SAMPLES']/'group-g2c.invite',envelope,ops,expected_member=True)
    name=run+'-s55-'+feature
    ops['save'](STATE/(name+'-intent.json'),compact(envelope))
    output=ops['captured'](['flock','-n',ops['LOCK'],'python3','-I','-B','-c',auth['ROLES'],source,image,PROGRAM],
                           compact(dict(feature=kind,ends_at=envelope['ends_at'],**grant)),name=name,timeout=240)
    for line in output.stdout.splitlines():
        print(json.dumps(json.loads(line),ensure_ascii=False))
    return output.returncode


if __name__=='__main__':
    raise SystemExit(main())
