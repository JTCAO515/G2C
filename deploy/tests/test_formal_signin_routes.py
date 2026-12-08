"""Formal sign-in routes, signer commands and renewal (contract ACCOUNT-SIGNIN@1, #1883).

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
    def __init__(self):
        self.next,self.active,self.calls=scope_for(ISSUER,POOL),True,[]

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

    def account_active(self,scope):
        self.calls.append(('active',scope))
        return self.active


def claims(token):
    middle=token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(middle+'='*(-len(middle)%4)))


@pytest.fixture
def world(tmp_path,monkeypatch):
    monkeypatch.setenv('CJ_ENV','local')
    monkeypatch.setenv('CJ_FORMAL_SIGNIN_METHODS','email,apple')
    auth=tmp_path/'auth'
    dev_auth.init(auth,[POOL,UNLISTED,INVITED])
    database=Database((None,int(time.time())+10*86400,0))
    runtime=SimpleNamespace(auth=auth,demo_subjects=frozenset({POOL,INVITED}),database=lambda:database)
    fake=Core()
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
        yield SimpleNamespace(api=api,runtime=runtime,database=database,core=fake)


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
    for bad in (dict(version='ACCOUNT-email-challenge.1',email='a@b.c',language='fr'),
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


def test_load_worker_refuses_test_providers_and_log_mailer_on_hk():
    connect=lambda:None
    with pytest.raises(ValueError):
        formal_signin.enabled_methods(dict(CJ_FORMAL_SIGNIN_METHODS='email,email'))
    with pytest.raises(ValueError):
        formal_signin.enabled_methods(dict(CJ_FORMAL_SIGNIN_METHODS='password'))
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
    assert type(signin.mailer) is DirectMail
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
    # Email not enabled: no mailer is built even with the switch on.
    apple=keys_env(CJ_FORMAL_SIGNIN_METHODS='apple',CJ_FORMAL_SIGNIN_APPLE_AUDIENCE='space.go2china.app')
    assert formal_signin.load_worker(dict(apple,CJ_FORMAL_SIGNIN_MAILER='directmail'),connect=connect).mailer is None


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
