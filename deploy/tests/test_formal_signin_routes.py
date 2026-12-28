"""Formal sign-in routes, signer commands and renewal (contracts ACCOUNT-SIGNIN@1 and @1.1, #1883, #2540).

The worker-side core (cj_auth.formal_signin) has its own PG suite (group formal_signin); here a fake core
stands behind the real private socket and HTTP routes.
"""
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import pytest

import dev_auth
from cj_api.local_app import ISSUER, scope_for
from cj_auth import formal_signin as core
from deploy.hk import demo_login, formal_signin

POOL='m4-synthetic-demo-0000000000aa'
UNLISTED='m4-synthetic-demo-0000000000bb'
INVITED='m4-synthetic-demo-0123456789ab'
NONCE_ID='n'*22
NONCE='x'*43
TOKEN='aaa.bbb.ccc'
CHALLENGE='c'*22


class Database:
    def __init__(self,row):
        self.row,self.queries=row,[]

    @contextmanager
    def connect(self,scope):
        self.scope=scope
        yield self

    def execute(self,query,parameters):
        assert query.startswith('SELECT') and parameters==(self.scope,)
        self.queries.append(query)
        return self

    def fetchone(self):
        return self.row


class Core:
    """Stands in for cj_auth.formal_signin.FormalSignin; `next` picks the outcome."""
    def __init__(self,methods=('apple','email')):
        self.next,self.active,self.calls=scope_for(ISSUER,POOL),True,[]
        self.c=SimpleNamespace(methods=methods)
        self.floor,self.gate=0,None

    def _outcome(self):
        if isinstance(self.next,Exception):raise self.next
        return self.next

    def issue_nonce(self,method):
        self.calls.append(('nonce',method))
        return dict(nonce_id=NONCE_ID,nonce=NONCE,expires_at='2026-12-07T00:10:00Z')

    def email_challenge(self,email,language):
        self.calls.append(('email',email,language))
        return dict(challenge_id=CHALLENGE,expires_at='2026-12-07T00:10:00Z')

    def sign_in_token(self,method,nonce_id,nonce,token):
        self.calls.append(('token',method,nonce_id,nonce,token))
        return self._outcome()

    def sign_in_code(self,method,challenge_id,code):
        self.calls.append(('code',method,challenge_id,code))
        return self._outcome()

    def sign_in_password(self,email,password):
        self.calls.append(('password',email,len(password)))  # never the password itself
        if self.gate is not None:self.gate.wait(10)
        return self._outcome()

    def password_setup(self,challenge_id,code,password):
        self.calls.append(('password-setup',challenge_id,code,len(password)))
        return self._outcome(),self.floor

    def account_active(self,scope):
        self.calls.append(('active',scope))
        return self.active


def claims(token):
    middle=token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(middle+'='*(-len(middle)%4)))


class CountingQueue:
    """The lane's work queue, counted: a test can wait until requests have really been queued."""
    made=[]

    def __init__(self):
        import queue
        self.inner,self.puts=queue.Queue(),0
        CountingQueue.made.append(self)

    def put(self,item):
        if item is not None:self.puts+=1
        self.inner.put(item)

    def get(self):
        return self.inner.get()


def _world(tmp_path,monkeypatch,methods):
    CountingQueue.made.clear()
    monkeypatch.setattr(formal_signin,'queue',SimpleNamespace(Queue=CountingQueue))
    monkeypatch.setenv('CJ_ENV','local')
    monkeypatch.setenv('CJ_FORMAL_SIGNIN_METHODS',','.join(methods))
    auth=tmp_path/'auth'
    dev_auth.init(auth,[POOL,UNLISTED,INVITED])
    database=Database((None,int(time.time())+10*86400,0))
    runtime=SimpleNamespace(auth=auth,demo_subjects=frozenset({POOL,INVITED}),database=lambda:database)
    fake=Core(tuple(m for m in formal_signin.ORDER if m in methods))
    monkeypatch.setattr(formal_signin,'load_worker',lambda *a,**k:fake)
    temporary=tempfile.TemporaryDirectory(prefix='g2c-formal-',dir='/tmp')
    app=FastAPI()

    @app.middleware('http')
    async def request_id(request:Request,call_next):
        request.state.request_id=str(uuid4())
        return await call_next(request)

    demo_login.register_demo_login(app)
    with temporary,patch.object(demo_login,'SOCKET',Path(temporary.name)/'login.sock'), \
            demo_login.signing_socket(runtime),TestClient(app) as api:
        yield SimpleNamespace(api=api,runtime=runtime,database=database,core=fake,root=Path(temporary.name))


@pytest.fixture
def world(tmp_path,monkeypatch):
    yield from _world(tmp_path,monkeypatch,('email','apple'))


@pytest.fixture
def pworld(tmp_path,monkeypatch):
    yield from _world(tmp_path,monkeypatch,('email','password'))


def post(api,path,body,**headers):
    return api.post(path,json=body,headers=headers)


def test_options_and_fixed_method_order(world):
    response=world.api.get('/v2/account-signin-options')
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert response.json()==dict(version='ACCOUNT-signin-options.1',methods=['apple','email'])
    assert world.api.get('/v2/account-signin-options?x=1').status_code==400


def test_nonce_and_email_challenge_shapes(world):
    nonce=post(world.api,'/v2/account-signin-nonces',dict(version='ACCOUNT-signin-nonce.1',method='apple'))
    assert nonce.status_code==200 and nonce.json()==dict(version='ACCOUNT-signin-nonce.1',nonce_id=NONCE_ID,
                                                          nonce=NONCE,expires_at='2026-12-07T00:10:00Z')
    # google is not enabled: refused at the API, never forwarded
    assert post(world.api,'/v2/account-signin-nonces',dict(version='ACCOUNT-signin-nonce.1',method='google')).status_code==400
    email=post(world.api,'/v2/account-email-challenges',
               dict(version='ACCOUNT-email-challenge.1',email='Ünïcode@Example.com',language='zh'))
    assert email.status_code==202 and email.json()['challenge_id']==CHALLENGE
    assert ('email','Ünïcode@Example.com','zh') in world.core.calls
    for lang in ('en','zh','fr','ja','ru','es','ko','de'):
        res=post(world.api,'/v2/account-email-challenges',
                 dict(version='ACCOUNT-email-challenge.1',email='traveller@example.com',language=lang))
        assert res.status_code==202 and ('email','traveller@example.com',lang) in world.core.calls
    for raw_lang,expected_lang in (('zh-Hans','zh'),('fr-FR','fr'),('ja-JP','ja'),('de-DE','de'),('pt-BR','en'),('zh-Hant','en'),('ar','en')):
        res=post(world.api,'/v2/account-email-challenges',
                 dict(version='ACCOUNT-email-challenge.1',email='fallback@example.com',language=raw_lang))
        assert res.status_code==202 and world.core.calls[-1]==('email','fallback@example.com',expected_lang)
    for bad in (dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language=''),
                dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language='   '),
                dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language='en\r\n'),
                dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language='a'*40),
                dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language=None),
                dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language=123),
                dict(version='ACCOUNT-email-challenge.1',email='',language='en'),
                dict(version='ACCOUNT-email-challenge.1',email='no-at-sign',language='en'),
                dict(version='ACCOUNT-email-challenge.1',email='a@b@c.d',language='en'),
                dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language='en',extra=1)):
        assert post(world.api,'/v2/account-email-challenges',bad).status_code==400
    duplicate=world.api.post('/v2/account-signin-nonces',content='{"version":"ACCOUNT-signin-nonce.1","method":"apple","method":"apple"}',
                             headers={'Content-Type':'application/json'})
    assert duplicate.status_code==400


def test_session_grant_is_account_session_through_the_demo_row(world):
    body=dict(version='ACCOUNT-signin.1',method='apple',nonce_id=NONCE_ID,nonce=NONCE,id_token=TOKEN)
    response=post(world.api,'/v2/account-sessions',body)
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    grant=response.json()
    assert set(grant)=={'version','access_token','subject','expires_at'}
    assert grant['version']=='ACCOUNT-session.1' and grant['subject']==POOL
    token=claims(grant['access_token'])
    assert token['sub']==POOL and 604798<=token['exp']-token['iat']<=604800 and token['exp']<=world.database.row[1]
    assert 'demo_invite_digest IS NULL' in world.database.queries[-1] and world.database.scope==scope_for(ISSUER,POOL)
    assert TOKEN not in response.text and NONCE not in response.text
    code=post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='email',challenge_id=CHALLENGE,code='012345'))
    assert code.status_code==200 and code.json()['subject']==POOL


@pytest.mark.parametrize('outcome,status,code',(
    (core.Denied('x'),401,'ACCOUNT_SIGNIN_DENIED'),
    (core.NotOpen(),403,'ACCOUNT_SIGNIN_NOT_OPEN'),
    (core.Unavailable('pool exhausted'),503,'ACCOUNT_SIGNIN_UNAVAILABLE'),
    (scope_for(ISSUER,UNLISTED),503,'ACCOUNT_SIGNIN_UNAVAILABLE'),  # a pool account outside the listed subjects
))
def test_refusals_carry_no_detail(world,outcome,status,code):
    world.core.next=outcome
    response=post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='apple',nonce_id=NONCE_ID,
                                                       nonce=NONCE,id_token=TOKEN))
    assert response.status_code==status and response.json()['error']['code']==code
    assert response.headers['cache-control']=='no-store' and 'pool' not in response.text


def test_replayed_nonce_denied_spends_budget_unlike_unavailable(world):
    world.core.next=core.Denied('nonce')
    answers=[post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='apple',nonce_id=NONCE_ID,
                                                        nonce=NONCE,id_token=TOKEN)).status_code for _ in range(7)]
    assert answers[:5]==[401]*5 and answers[5:]==[503,503]


def test_demo_row_missing_or_revoked_gives_no_session(world):
    world.database.row=None
    response=post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='email',challenge_id=CHALLENGE,code='000000'))
    assert response.status_code==503


def test_link_required_returns_challenge(world):
    world.core.next=core.LinkRequired(CHALLENGE,'2026-12-07T00:10:00Z')
    response=post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='apple',nonce_id=NONCE_ID,
                                                       nonce=NONCE,id_token=TOKEN))
    assert response.status_code==409 and response.headers['cache-control']=='no-store'
    body=response.json()
    assert body['error']['code']=='ACCOUNT_LINK_REQUIRED'
    assert body['challenge_id']==CHALLENGE and body['expires_at']=='2026-12-07T00:10:00Z'


@pytest.mark.parametrize('body',(
    dict(version='ACCOUNT-signin.1',method='google',nonce_id=NONCE_ID,nonce=NONCE,id_token=TOKEN),  # not enabled
    dict(version='ACCOUNT-signin.1',method='apple',nonce_id='short',nonce=NONCE,id_token=TOKEN),
    dict(version='ACCOUNT-signin.1',method='apple',nonce_id=NONCE_ID,nonce=NONCE,id_token='not a jwt'),
    dict(version='ACCOUNT-signin.1',method='email',challenge_id=CHALLENGE,code='12345'),
    dict(version='ACCOUNT-signin.1',method='link',challenge_id=CHALLENGE,code='123456',extra='x'),
    dict(version='ACCOUNT-signin.2',method='email',challenge_id=CHALLENGE,code='123456'),
    dict(version='ACCOUNT-signin.1',method='password',challenge_id=CHALLENGE,code='123456'),
))
def test_shape_refused_before_the_socket(world,body):
    before=len(world.core.calls)
    assert post(world.api,'/v2/account-sessions',body).status_code==400
    assert len(world.core.calls)==before


def test_formal_account_renews_only_while_active(world):
    first=post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='email',challenge_id=CHALLENGE,code='000000'))
    token=first.json()['access_token']
    route='/v2/demo-session-renewals';command=dict(version=demo_login.RENEW_VERSION)
    renewed=post(world.api,route,command,Authorization='Bearer '+token)
    assert renewed.status_code==200 and renewed.json()['version']=='ACCOUNT-session.1'
    assert ('active',scope_for(ISSUER,POOL)) in world.core.calls
    world.core.active=False  # retired by account erasure, or no identity left
    assert post(world.api,route,command,Authorization='Bearer '+token).status_code==401
    world.core.active=True
    world.database.row=(None,world.database.row[1],claims(token)['iat']+1)  # session floor moved past the token
    assert post(world.api,route,command,Authorization='Bearer '+token).status_code==401


def test_renew_without_formal_core_keeps_old_behaviour(world):
    token=dev_auth.token(world.runtime.auth,POOL,30)
    assert demo_login.renew(world.runtime,token) is None  # digest NULL row, feature off
    assert demo_login.renew(world.runtime,token,world.core)['version']=='ACCOUNT-session.1'
    # an invitation code never opens a pool account
    assert demo_login.exchange(world.runtime,'D1-0000000000aa.'+'x'*22) is None


def test_routes_absent_while_off(tmp_path,monkeypatch):
    monkeypatch.delenv('CJ_FORMAL_SIGNIN_METHODS',raising=False)
    app=FastAPI()
    demo_login.register_demo_login(app)
    paths={route.path for route in app.routes}
    assert not any(path.startswith('/v2/account-') for path in paths)
    assert '/v2/demo-session-renewals' in paths
    assert formal_signin.load_worker({}) is None


def keys_env(**extra):
    return dict(CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64=base64.b64encode(b'i'*32).decode(),
                CJ_FORMAL_SIGNIN_CODE_KEY_B64=base64.b64encode(b'c'*32).decode(),**extra)


def test_load_worker_reads_the_daily_caps_or_keeps_the_defaults():
    """ADR-0017: absent keeps 20 accounts and 300 mails; anything but a plain bounded decimal refuses to start."""
    base=keys_env(CJ_FORMAL_SIGNIN_METHODS='email',CJ_FORMAL_SIGNIN_TEST_MAILER='log')
    signin=formal_signin.load_worker(base,connect=lambda:None)
    assert (signin.c.daily_accounts,signin.c.daily_mails)==(20,300)
    signin=formal_signin.load_worker(dict(base,CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS='35',CJ_FORMAL_SIGNIN_DAILY_MAILS='500'),
                                     connect=lambda:None)
    assert (signin.c.daily_accounts,signin.c.daily_mails)==(35,500)
    for name in formal_signin.DAILY_ENV.values():
        for bad in ('','0','-3','+3','07',' 7','7 ','1e2','100000','1000000'):
            with pytest.raises(ValueError):
                formal_signin.load_worker(dict(base,**{name:bad}),connect=lambda:None)


def test_load_worker_refuses_test_providers_and_log_mailer_on_hk():
    connect=lambda:None
    with pytest.raises(ValueError):
        formal_signin.enabled_methods(dict(CJ_FORMAL_SIGNIN_METHODS='email,email'))
    with pytest.raises(ValueError):
        formal_signin.enabled_methods(dict(CJ_FORMAL_SIGNIN_METHODS='passkey'))
    assert formal_signin.enabled_methods(dict(CJ_FORMAL_SIGNIN_METHODS='password,email,google')) \
        ==('google','email','password')
    jwks=json.dumps(dict(keys=[]))
    local=keys_env(CJ_FORMAL_SIGNIN_METHODS='apple,email',CJ_FORMAL_SIGNIN_TEST_JWKS_JSON=jwks,
                   CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app',CJ_FORMAL_SIGNIN_TEST_MAILER='log')
    signin=formal_signin.load_worker(local,connect=connect)
    assert signin.c.methods==('apple','email') and signin.c.admission=='closed'
    with pytest.raises(ValueError):  # no mailer configured
        formal_signin.load_worker({k:v for k,v in local.items() if k!='CJ_FORMAL_SIGNIN_TEST_MAILER'},connect=connect)
    real=dict(local,CJ_FORMAL_SIGNIN_METHODS='apple');del real['CJ_FORMAL_SIGNIN_TEST_JWKS_JSON']
    from cj_auth.provider_keys import ProviderKeys
    assert isinstance(formal_signin.load_worker(real,connect=connect).c.profiles['apple'].keys,ProviderKeys)
    assert isinstance(formal_signin.load_worker(dict(real,CJ_DEPLOY_TARGET='hk-beta'),connect=connect)
                      .c.profiles['apple'].keys,ProviderKeys)  # Apple's published keys only
    with pytest.raises(ValueError):  # the provider audience is required
        formal_signin.load_worker({k:v for k,v in real.items() if k!='CJ_FORMAL_SIGNIN_APPLE_AUDIENCE'},connect=connect)
    with pytest.raises(ValueError):  # hk-beta: no test key set
        formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_METHODS='apple',CJ_DEPLOY_TARGET='hk-beta'),connect=connect)
    with pytest.raises(ValueError):  # hk-beta: no log mailer
        formal_signin.load_worker(dict(real,CJ_FORMAL_SIGNIN_METHODS='email',CJ_DEPLOY_TARGET='hk-beta'),connect=connect)
    with pytest.raises(ValueError):  # same key twice
        formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_CODE_KEY_B64=local['CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64']),
                                  connect=connect)
    with pytest.raises(ValueError):
        formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_ALLOWLIST_JSON='["not-hex"]'),connect=connect)
    with pytest.raises(ValueError):  # no connection configured
        formal_signin.load_worker(local)


DIRECTMAIL=dict(CJ_DIRECTMAIL_ACCESS_KEY_ID='fixtureKeyId0001',CJ_DIRECTMAIL_ACCESS_KEY_SECRET='fixtureSecretValue0000000000001',
                CJ_DIRECTMAIL_ACCOUNT_NAME='no-reply@mail.example.test')


def test_directmail_is_built_only_behind_its_own_switch():
    """#1883: real mail is a worker switch, off by default; the test mailer and DirectMail never mix."""
    from cj_auth.directmail import DirectMail
    connect=lambda:None
    hk=keys_env(CJ_FORMAL_SIGNIN_METHODS='email',CJ_DEPLOY_TARGET='hk-beta')
    with pytest.raises(ValueError):  # credentials alone send nothing: the switch is off
        formal_signin.load_worker(dict(hk,**DIRECTMAIL),connect=connect)
    signin=formal_signin.load_worker(dict(hk,CJ_FORMAL_SIGNIN_MAILER='directmail',**DIRECTMAIL),connect=connect)
    assert type(signin.mailer) is DirectMail and callable(signin.mailer._log)
    local=keys_env(CJ_FORMAL_SIGNIN_METHODS='email')
    assert type(formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_MAILER='directmail',**DIRECTMAIL),
                                          connect=connect).mailer) is DirectMail
    assert type(formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_TEST_MAILER='log'),connect=connect).mailer) \
        is formal_signin.LogMailer
    for name in DIRECTMAIL:  # every credential is required
        environ=dict(hk,CJ_FORMAL_SIGNIN_MAILER='directmail',**DIRECTMAIL);del environ[name]
        with pytest.raises(ValueError) as caught:
            formal_signin.load_worker(environ,connect=connect)
        assert not any(value in str(caught.value) for value in DIRECTMAIL.values())
    for value in ('log','DirectMail','directmail ','smtp',' '):
        with pytest.raises(ValueError):
            formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_MAILER=value,CJ_FORMAL_SIGNIN_TEST_MAILER='log',
                                           **DIRECTMAIL),connect=connect)
    with pytest.raises(ValueError):  # one mailer only
        formal_signin.load_worker(dict(local,CJ_FORMAL_SIGNIN_MAILER='directmail',CJ_FORMAL_SIGNIN_TEST_MAILER='log',
                                       **DIRECTMAIL),connect=connect)
    with pytest.raises(ValueError) as caught:  # a bad credential shape is refused without echoing it
        formal_signin.load_worker(dict(hk,CJ_FORMAL_SIGNIN_MAILER='directmail',
                                       **dict(DIRECTMAIL,CJ_DIRECTMAIL_ACCESS_KEY_SECRET='bad secret 0000000')),connect=connect)
    assert 'bad secret' not in str(caught.value)
    # Apple/Google only (@1.1 Gate): a configured mailer is built for link codes; without one there is none, and a
    # link code then answers 503 (cj_auth.formal_signin._link_code) instead of a 409 whose code never arrives.
    apple=keys_env(CJ_FORMAL_SIGNIN_METHODS='apple',CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app')
    assert type(formal_signin.load_worker(dict(apple,CJ_FORMAL_SIGNIN_MAILER='directmail',**DIRECTMAIL),
                                          connect=connect).mailer) is DirectMail
    assert formal_signin.load_worker(apple,connect=connect).mailer is None
    assert formal_signin.load_worker(dict(apple,CJ_DEPLOY_TARGET='hk-beta'),connect=connect).mailer is None
    with pytest.raises(ValueError):  # the switch on without credentials is still refused
        formal_signin.load_worker(dict(apple,CJ_FORMAL_SIGNIN_MAILER='directmail'),connect=connect)


def test_directmail_names_are_worker_only_registered_keys():
    from deploy.hk import configuration
    names={'CJ_FORMAL_SIGNIN_MAILER',*DIRECTMAIL}
    assert names<=configuration.FORMAL_SIGNIN_WORKER
    assert not names&configuration.FORMAL_SIGNIN_API and not names&configuration.COMMON_ENV_NAMES
    assert formal_signin.MAILER_ENV=='CJ_FORMAL_SIGNIN_MAILER' and set(formal_signin.DIRECTMAIL_ENV)==set(DIRECTMAIL)


def test_worker_answer_shape_is_exact(world):
    with patch.object(formal_signin,'command',lambda runtime,formal,value:dict(outcome='link')):
        response=post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='apple',nonce_id=NONCE_ID,
                                                           nonce=NONCE,id_token=TOKEN))
    assert response.status_code==503 and response.json()['error']['code']=='ACCOUNT_SIGNIN_UNAVAILABLE'
    with patch.object(formal_signin,'command',lambda runtime,formal,value:dict(outcome='denied',extra='x')):
        assert post(world.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='email',
            challenge_id=CHALLENGE,code='123456')).status_code==503


def test_test_providers_refused_on_any_deployment_target():
    jwks=json.dumps(dict(keys=[]))
    env=keys_env(CJ_FORMAL_SIGNIN_METHODS='apple',CJ_FORMAL_SIGNIN_TEST_JWKS_JSON=jwks,
                 CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app',CJ_DEPLOY_TARGET='staging-somewhere')
    with pytest.raises(ValueError):
        formal_signin.load_worker(env,connect=lambda:None)


# ACCOUNT-SIGNIN@1.1: password and password-setup (ADR-0013) --------------------------------------------------
PASSWORD='correct horse battery'


def password_body(**extra):
    return dict(version='ACCOUNT-signin.1',method='password',email='Traveller@Example.com',password=PASSWORD,**extra)


def setup_body(**extra):
    return dict(version='ACCOUNT-signin.1',method='password-setup',challenge_id=CHALLENGE,code='012345',
                password=PASSWORD,**extra)


def test_options_list_password_last(pworld):
    assert pworld.api.get('/v2/account-signin-options').json()['methods']==['email','password']
    assert (pworld.root/formal_signin.PASSWORD_SOCKET_NAME).is_socket()


def test_password_lane_absent_while_password_off(world):
    assert not (world.root/formal_signin.PASSWORD_SOCKET_NAME).exists()
    assert post(world.api,'/v2/account-sessions',password_body()).status_code==400
    assert post(world.api,'/v2/account-sessions',setup_body()).status_code==400
    assert not any(call[0].startswith('password') for call in world.core.calls)


def test_password_grants_an_account_session(pworld,capsys):
    response=post(pworld.api,'/v2/account-sessions',password_body())
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert response.json()['version']=='ACCOUNT-session.1' and response.json()['subject']==POOL
    assert ('password','Traveller@Example.com',len(PASSWORD)) in pworld.core.calls
    out=capsys.readouterr()
    assert PASSWORD not in response.text and PASSWORD not in out.out and PASSWORD not in out.err


def test_password_setup_signs_only_once_the_clock_reaches_the_floor(pworld):
    pworld.core.floor=int(time.time())+1
    started=time.monotonic()
    response=post(pworld.api,'/v2/account-sessions',setup_body())
    assert response.status_code==200
    assert claims(response.json()['access_token'])['iat']>=pworld.core.floor
    assert time.monotonic()-started<formal_signin.FLOOR_WAIT+1
    pworld.core.floor=int(time.time())+30  # never reached in time: no session rather than one below the floor
    assert post(pworld.api,'/v2/account-sessions',setup_body()).status_code==503


@pytest.mark.parametrize('rule',formal_signin.PASSWORD_RULES)
def test_password_rejected_names_the_rule_and_spends_no_budget(pworld,rule):
    pworld.core.next=core.PasswordRejected(rule)
    for _ in range(8):
        response=post(pworld.api,'/v2/account-sessions',setup_body())
        assert response.status_code==400 and response.headers['cache-control']=='no-store'
        body=response.json()
        assert body['error']['code']=='ACCOUNT_PASSWORD_REJECTED' and body['password_rule']==rule
        assert PASSWORD not in response.text


def test_password_failures_have_their_own_budget(pworld):
    pworld.core.next=core.Denied('x')
    answers=[post(pworld.api,'/v2/account-sessions',password_body()).status_code for _ in range(7)]
    assert answers[:5]==[401]*5 and answers[5:]==[503,503]
    pworld.core.next=scope_for(ISSUER,POOL)  # email codes still work: a separate budget (ADR-0013 section 7)
    assert post(pworld.api,'/v2/account-sessions',dict(version='ACCOUNT-signin.1',method='email',
                                                     challenge_id=CHALLENGE,code='012345')).status_code==200
    assert post(pworld.api,'/v2/account-email-challenges',dict(version='ACCOUNT-email-challenge.1',
                                                             email='a@example.com',language='en')).status_code==202


@pytest.mark.parametrize('outcome,status,code',(
    (core.Denied('x'),401,'ACCOUNT_SIGNIN_DENIED'),
    (core.NotOpen(),403,'ACCOUNT_SIGNIN_NOT_OPEN'),
    (core.Unavailable('busy'),503,'ACCOUNT_SIGNIN_UNAVAILABLE'),
))
def test_password_setup_refusals(pworld,outcome,status,code):
    pworld.core.next=outcome
    response=post(pworld.api,'/v2/account-sessions',setup_body())
    assert response.status_code==status and response.json()['error']['code']==code


@pytest.mark.parametrize('body',(
    password_body(extra='x'),
    dict(version='ACCOUNT-signin.1',method='password',email='a@example.com'),
    dict(version='ACCOUNT-signin.1',method='password',email='no-at-sign',password=PASSWORD),
    dict(version='ACCOUNT-signin.1',method='password',email='a@example.com',password=''),
    dict(version='ACCOUNT-signin.1',method='password',email='a@example.com',password='x'*257),
    dict(version='ACCOUNT-signin.1',method='password',email='a@example.com',password=12345678),
    dict(version='ACCOUNT-signin.1',method='password-setup',challenge_id=CHALLENGE,code='12345',password=PASSWORD),
    dict(version='ACCOUNT-signin.1',method='password-setup',challenge_id='short',code='123456',password=PASSWORD),
    dict(version='ACCOUNT-signin.1',method='password-setup',challenge_id=CHALLENGE,code='123456'),
    dict(version='ACCOUNT-signin.1',method='password-setup',email='a@example.com',challenge_id=CHALLENGE,code='123456',
         password=PASSWORD),
))
def test_password_shapes_refused_before_the_socket(pworld,body):
    before=len(pworld.core.calls)
    assert post(pworld.api,'/v2/account-sessions',body).status_code==400
    assert len(pworld.core.calls)==before


def test_password_bodies_may_be_larger_but_others_keep_4096(pworld):
    escaped='\\u00e9'*256  # 256 code points, each \u-escaped: about 1.5 KiB of JSON
    body='{"version":"ACCOUNT-signin.1","method":"password","email":"a@example.com","password":"%s"}' % escaped
    padded=body[:-1]+' '*(5000-len(body))+'}'
    assert post_raw(pworld.api,padded).status_code==200
    code=('{"version":"ACCOUNT-signin.1","method":"email","challenge_id":"%s","code":"012345"}' % CHALLENGE)
    assert post_raw(pworld.api,code[:-1]+' '*(5000-len(code))+'}').status_code==400
    assert post_raw(pworld.api,body[:-1]+' '*(9000-len(body))+'}').status_code==400


def post_raw(api,text):
    return api.post('/v2/account-sessions',content=text.encode(),headers={'Content-Type':'application/json'})


def _lane_ask(line):
    return formal_signin._ask(line,password=True)


def test_full_lane_answers_at_once_and_never_slows_the_signer(pworld):
    import threading
    gate=threading.Event()
    pworld.core.gate=gate
    line=json.dumps(password_body())
    answers=[]
    held=[threading.Thread(target=lambda:answers.append(_lane_ask(line))) for _ in range(formal_signin.LANE_WORKERS+formal_signin.LANE_WAITING)]
    for thread in held:thread.start()
    lane,=CountingQueue.made
    deadline=time.monotonic()+10
    while lane.puts<len(held) and time.monotonic()<deadline:time.sleep(0.01)  # all five hold a slot
    assert lane.puts==len(held)
    started=time.monotonic()
    assert _lane_ask(line)=={'outcome':'unavailable'}  # sixth: refused at once, not queued
    assert time.monotonic()-started<1
    started=time.monotonic()  # the signer socket is not behind the lane
    nonce=pworld.api.get('/v2/account-signin-options')
    challenge=post(pworld.api,'/v2/account-email-challenges',dict(version='ACCOUNT-email-challenge.1',email='a@example.com',
                                                                 language='en'))
    assert nonce.status_code==200 and challenge.status_code==202 and time.monotonic()-started<1
    gate.set()
    for thread in held:thread.join(10)
    assert [a['outcome'] for a in answers]==['grant']*len(held)


def test_lane_drops_requests_that_waited_too_long(monkeypatch):
    import socket as sockets
    import threading
    gate=threading.Event()

    def slow(runtime,formal,value):  # a processed request answers "denied"; a dropped one never reaches here
        gate.wait(10)
        return dict(outcome='denied')
    monkeypatch.setattr(formal_signin,'password_command',slow)
    fake=Core(('email','password'))
    root=Path(tempfile.mkdtemp(prefix='g2c-lane-',dir='/tmp'))
    try:
        with formal_signin.password_lane(None,fake,root,workers=1,waiting=2,max_wait=0.3) as path:
            def ask():
                with sockets.socket(sockets.AF_UNIX,sockets.SOCK_STREAM) as channel:
                    channel.settimeout(10)
                    channel.connect(str(path))
                    channel.sendall(json.dumps(password_body()).encode()+b'\n')
                    return json.loads(channel.makefile('rb').readline())
            answers={}
            first=threading.Thread(target=lambda:answers.update(first=ask()))
            first.start()
            time.sleep(0.2)
            second=threading.Thread(target=lambda:answers.update(second=ask()))
            second.start()
            time.sleep(0.6)  # the second has now waited longer than max_wait
            gate.set()
            first.join(10);second.join(10)
            assert answers=={'first':{'formal':{'outcome':'denied'}},'second':{'formal':{'outcome':'unavailable'}}}
            assert stat_mode(path)==0o600
        assert not path.exists()
    finally:
        import shutil
        shutil.rmtree(root,ignore_errors=True)


def stat_mode(path):
    import stat
    return stat.S_IMODE(path.lstat().st_mode)


def test_password_command_never_echoes_the_password():
    fake=Core(('email','password'))
    fake.next=RuntimeError(PASSWORD)  # even an unexpected error from the core
    with pytest.raises(RuntimeError):
        formal_signin.password_command(None,fake,password_body())
    for bad in (dict(password_body(),version='ACCOUNT-signin.2'),dict(password_body(),method='email'),
                dict(setup_body(),email='a@example.com')):
        with pytest.raises(ValueError) as caught:
            formal_signin.password_command(None,fake,bad)
        assert PASSWORD not in str(caught.value)
    assert formal_signin.password_command(None,None,password_body())=={'outcome':'unavailable'}


def test_hk_refuses_password_with_the_sample_list(monkeypatch):
    env=keys_env(CJ_FORMAL_SIGNIN_METHODS='email,password',CJ_DEPLOY_TARGET='hk-beta',CJ_FORMAL_SIGNIN_MAILER='directmail',
                 **DIRECTMAIL)
    assert core.common_passwords()[0].startswith('https://github.com/danielmiessler/SecLists/')
    assert formal_signin.load_worker(env,connect=lambda:None).c.methods==('email','password')
    monkeypatch.setattr(core,'common_passwords',lambda path=None:('sample',frozenset({'password'})))
    with pytest.raises(ValueError,match='approved common-password list'):
        formal_signin.load_worker(env,connect=lambda:None)
    assert formal_signin.load_worker(dict(env,CJ_FORMAL_SIGNIN_METHODS='email'),connect=lambda:None) is not None
    local=keys_env(CJ_FORMAL_SIGNIN_METHODS='password',CJ_FORMAL_SIGNIN_TEST_MAILER='log')
    assert formal_signin.load_worker(local,connect=lambda:None).c.methods==('password',)
    with pytest.raises(ValueError):  # password needs codes for setup: a mailer is required
        formal_signin.load_worker(keys_env(CJ_FORMAL_SIGNIN_METHODS='password'),connect=lambda:None)


def test_provider_keys_are_warmed_off_the_signer_lock():
    """C8 review: Apple/Google key fetches happen in a daemon thread, not inside the single-threaded signer."""
    import threading
    class Keys:
        def __init__(self):self.calls,self.done=0,threading.Event()
        def warm(self):
            self.calls+=1
            assert not core.SIGNER_LOCK.locked()
            self.done.set()
            return True
    apple,google=Keys(),Keys()
    formal=SimpleNamespace(c=SimpleNamespace(profiles=dict(apple=SimpleNamespace(keys=apple),
                                                           google=SimpleNamespace(keys=google))))
    with formal_signin.provider_warmup(formal,every=0.01):
        assert apple.done.wait(2) and google.done.wait(2)
    seen=apple.calls
    time.sleep(0.05)
    assert apple.calls==seen  # stopped with the signer
    with formal_signin.provider_warmup(None):pass  # formal sign-in off: no thread
    with formal_signin.provider_warmup(SimpleNamespace(c=SimpleNamespace(profiles={}))):pass  # email/password only


def test_provider_audience_is_read_once_per_provider():
    jwks=json.dumps(dict(keys=[]))
    env=keys_env(CJ_FORMAL_SIGNIN_METHODS='apple,google',CJ_FORMAL_SIGNIN_TEST_JWKS_JSON=jwks,
                 CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app',
                 CJ_FORMAL_SIGNIN_GOOGLE_AUDIENCE='client.apps.googleusercontent.com')
    profiles=formal_signin.load_worker(env,connect=lambda:None).c.profiles
    assert profiles['apple'].audience=='space.go2china.app'
    assert profiles['google'].audience=='client.apps.googleusercontent.com'


# #2408 Apple token revocation (CLEANUP-API@1.1) -----------------------------------------------------------------
def _apple_pem():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())


REVOCATION=dict(CJ_FORMAL_SIGNIN_APPLE_TEAM_ID='A1B2C3D4E5',CJ_FORMAL_SIGNIN_APPLE_KEY_ID='K1L2M3N4P5',
                CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64=base64.b64encode(_apple_pem()).decode(),
                CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64=base64.b64encode(b'r'*32).decode())
REVOCATION_CODE='c0123456789abcdef.0.rxyz.synthetic'


def test_apple_revocation_loads_only_with_apple_and_all_four_names():
    from cj_auth.apple_revocation import Revocation
    connect=lambda:None
    apple=keys_env(CJ_FORMAL_SIGNIN_METHODS='apple',CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app')
    assert formal_signin.load_worker(apple,connect=connect).apple_revocation is None  # none of the four: off
    service=formal_signin.load_worker(dict(apple,**REVOCATION),connect=connect).apple_revocation
    assert isinstance(service,Revocation) and service.client.client_id=='space.go2china.app' and service.connect is connect
    assert service.client.team_id=='A1B2C3D4E5' and service.client.key_id=='K1L2M3N4P5'
    web_apple=dict(apple, CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE='space.go2china.web', **REVOCATION)
    web_client=formal_signin.load_worker(web_apple,connect=connect)
    assert web_client.c.profiles['apple'].web_audience=='space.go2china.web'
    assert web_client.apple_revocation.client.client_id=='space.go2china.app'
    for bad in ('', '*', 'space.go2china.app', 'space.go2china.web,space.go2china.other', ' space.go2china.web'):
        with pytest.raises(ValueError):
            formal_signin.load_worker(dict(web_apple,CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE=bad),connect=connect)

    email=dict(keys_env(CJ_FORMAL_SIGNIN_METHODS='email',CJ_FORMAL_SIGNIN_TEST_MAILER='log'),**REVOCATION)
    assert formal_signin.load_worker(email,connect=connect).apple_revocation is None  # not read without `apple`
    refused=[{k:v for k,v in REVOCATION.items() if k!=name} for name in REVOCATION]
    refused+=[dict(REVOCATION,CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64=base64.b64encode(b'i'*32).decode()),  # = HMAC key
              dict(REVOCATION,CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64=base64.b64encode(b'c'*32).decode()),
              dict(REVOCATION,CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64=base64.b64encode(b'r'*31).decode()),
              dict(REVOCATION,CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64='not base64!'),
              dict(REVOCATION,CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64=base64.b64encode(b'-----BEGIN junk').decode()),
              dict(REVOCATION,CJ_FORMAL_SIGNIN_APPLE_TEAM_ID='a1b2c3d4e5'),
              dict(REVOCATION,CJ_FORMAL_SIGNIN_APPLE_KEY_ID='K1L2M3N4P5X')]
    for extra in refused:
        with pytest.raises(ValueError) as error:
            formal_signin.load_worker(dict(apple,**extra),connect=connect)
        assert not any(value in str(error.value) for value in extra.values())


def test_revocation_names_are_worker_only_registered_keys():
    from deploy.hk import configuration
    assert set(formal_signin.REVOCATION_ENV)==set(REVOCATION)<=configuration.FORMAL_SIGNIN_WORKER
    assert not set(REVOCATION)&configuration.FORMAL_SIGNIN_API and not set(REVOCATION)&configuration.COMMON_ENV_NAMES


def test_the_signer_queues_a_code_and_never_waits_for_apple(world):
    class Service:
        def __init__(self):
            self.codes,self.ok=[],True

        def submit(self,code):
            self.codes.append(code)
            return self.ok
    service=Service()
    assert formal_signin.forward_apple_revocation(REVOCATION_CODE)=='unavailable'  # not configured
    world.core.apple_revocation=service
    assert formal_signin.forward_apple_revocation(REVOCATION_CODE)=='queued' and service.codes==[REVOCATION_CODE]
    service.ok=False
    assert formal_signin.forward_apple_revocation(REVOCATION_CODE)=='unavailable'
    with pytest.raises(ValueError):  # a malformed command is a socket-level refusal, never queued
        formal_signin._ask(json.dumps(dict(version=formal_signin.REVOCATION_VERSION,code=REVOCATION_CODE,extra=1)),
                           timeout=formal_signin.REVOCATION_WAIT)
    assert service.codes==[REVOCATION_CODE]*2


def test_the_api_hands_codes_on_only_while_it_offers_apple(monkeypatch):
    from deploy.hk import configuration
    runtime=SimpleNamespace(demo_subjects=frozenset({POOL}))
    monkeypatch.setenv('CJ_FORMAL_SIGNIN_METHODS','email,apple')
    assert configuration.Runtime.apple_revocation(runtime) is formal_signin.forward_apple_revocation
    for methods,subjects in (('email',frozenset({POOL})),('','frozenset'),('apple',frozenset())):
        monkeypatch.setenv('CJ_FORMAL_SIGNIN_METHODS',methods)
        assert configuration.Runtime.apple_revocation(SimpleNamespace(
            demo_subjects=subjects if subjects!='frozenset' else frozenset({POOL}))) is None
