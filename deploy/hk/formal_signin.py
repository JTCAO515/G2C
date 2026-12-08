"""Formal sign-in routes and signer commands (contract ACCOUNT-SIGNIN@1, ADR-0011, #1883).

API side: four routes, registered only when CJ_FORMAL_SIGNIN_METHODS is non-empty (otherwise every path
answers 404 like an unknown path). They validate shape and forward one command line over the existing
private signer socket (demo_login.SOCKET); nothing here touches the database or a key.

Worker side: `load_worker` builds cj_auth.formal_signin.FormalSignin from the worker's own secrets (the
cj_signin_worker connection and the two HMAC keys). `command` answers one socket line; a session is signed
with the existing worker key and Demo rules (demo_login._grant), version ACCOUNT-session.1.
"""
import base64
import json
import os
import re
import socket
import sys

from fastapi import Request
from fastapi.responses import JSONResponse
import psycopg
from starlette.concurrency import run_in_threadpool

from cj_api.local_app import ISSUER,scope_for
from cj_api.message_routes import BodyError
from cj_strict_json import reject_duplicates

METHODS_ENV='CJ_FORMAL_SIGNIN_METHODS'
ADMISSION_ENV='CJ_FORMAL_SIGNIN_ADMISSION'
ALLOWLIST_ENV='CJ_FORMAL_SIGNIN_ALLOWLIST_JSON'
DATABASE_ENV='CJ_SIGNIN_WORKER_URI'
IDENTITY_KEY_ENV='CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64'
CODE_KEY_ENV='CJ_FORMAL_SIGNIN_CODE_KEY_B64'
AUDIENCE_ENV={'apple':'CJ_FORMAL_SIGNIN_APPLE_AUDIENCE','google':'CJ_FORMAL_SIGNIN_GOOGLE_AUDIENCE'}
# Local development only: a JWKS document standing in for Apple/Google. Refused on hk-beta.
TEST_JWKS_ENV='CJ_FORMAL_SIGNIN_TEST_JWKS_JSON'
TEST_MAILER_ENV='CJ_FORMAL_SIGNIN_TEST_MAILER'
# #1883 real email codes: Aliyun DirectMail (Singapore), worker.env only. The switch is off unless it says
# 'directmail'; the three credentials are read only then. JT creates and writes them himself.
MAILER_ENV='CJ_FORMAL_SIGNIN_MAILER'
DIRECTMAIL_ENV=('CJ_DIRECTMAIL_ACCESS_KEY_ID','CJ_DIRECTMAIL_ACCESS_KEY_SECRET','CJ_DIRECTMAIL_ACCOUNT_NAME')

OPTIONS_VERSION='ACCOUNT-signin-options.1'
NONCE_VERSION='ACCOUNT-signin-nonce.1'
EMAIL_VERSION='ACCOUNT-email-challenge.1'
SIGNIN_VERSION='ACCOUNT-signin.1'
SESSION_VERSION='ACCOUNT-session.1'
ORDER=('apple','google','email')
MAX_REQUEST=4096
MAX_RESPONSE=4096
ID=re.compile(r'[A-Za-z0-9_-]{22,64}')
NONCE=re.compile(r'[A-Za-z0-9_-]{43}')
CODE=re.compile(r'[0-9]{6}')
JWT=re.compile(r'[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+')
# Exact answer shapes from the worker (P2 review P3-2).
_ANSWER_KEYS={'grant':{'outcome','grant'},'nonce':{'outcome','nonce_id','nonce','expires_at'},
              'challenge':{'outcome','challenge_id','expires_at'},'link':{'outcome','challenge_id','expires_at'},
              'denied':{'outcome'},'not_open':{'outcome'},'unavailable':{'outcome'}}


def enabled_methods(environ=os.environ):
    """The fixed-order enabled methods; empty (the default) switches the whole feature off."""
    raw=environ.get(METHODS_ENV,'')
    if raw=='':return ()
    items=raw.split(',')
    if len(set(items))!=len(items) or any(item not in ORDER for item in items):
        raise ValueError('explicit formal sign-in methods required')
    return tuple(m for m in ORDER if m in items)


# Worker ------------------------------------------------------------------------------------------
class LogMailer:
    """Local development: the code goes to stderr. Refused on hk-beta, which sends real mail only (DirectMail)."""

    def send_code(self,email,code,language):
        print(f'FORMAL_SIGNIN_TEST_CODE {code}',file=sys.stderr,flush=True)


def _key(environ,name):
    try:value=base64.b64decode(environ[name],validate=True)
    except (KeyError,ValueError):raise ValueError('explicit formal sign-in key required') from None
    return value


def _test_keys(raw):
    import jwt
    document=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate test JWKS field'))
    if type(document) is not dict or set(document)!={'keys'} or type(document['keys']) is not list:
        raise ValueError('explicit test JWKS required')
    keys={}
    for item in document['keys']:
        if type(item) is not dict or item.get('kty')!='RSA' or type(item.get('kid')) is not str or item['kid'] in keys:
            raise ValueError('explicit test JWKS required')
        keys[item['kid']]=jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(item))
    return keys.get


def load_worker(environ=os.environ,*,connect=None,mailer=None):
    """None when the feature is off. Otherwise the configured FormalSignin, or ValueError."""
    from cj_auth import formal_signin as core
    methods=enabled_methods(environ)
    if not methods:return None
    # Test providers only on a plain local process: any deployment target refuses them (P2 review P3-3).
    hk=environ.get('CJ_DEPLOY_TARGET','')!=''
    admission=environ.get(ADMISSION_ENV,'closed')
    allowlist=json.loads(environ.get(ALLOWLIST_ENV,'[]'),
                         object_pairs_hook=reject_duplicates(ValueError,'duplicate allowlist field'))
    if type(allowlist) is not list or len(set(allowlist))!=len(allowlist):
        raise ValueError('explicit formal sign-in allowlist required')
    profiles={}
    for provider in core.PROVIDERS:
        if provider not in methods:continue
        if TEST_JWKS_ENV in environ:
            if hk:raise ValueError('test provider refused on hk-beta')
            keys=_test_keys(environ[TEST_JWKS_ENV])
        else:
            from cj_auth.provider_keys import ProviderKeys
            audience=environ.get(AUDIENCE_ENV[provider],'')
            if not audience:raise ValueError('explicit provider audience required')
            keys=ProviderKeys(provider,audience)  # the provider's published key set, fetched lazily
        profiles[provider]=core.ProviderProfile(provider,environ.get(AUDIENCE_ENV[provider],''),keys)
    real_mail=environ.get(MAILER_ENV,'')
    if real_mail not in ('','directmail'):raise ValueError('explicit formal sign-in mailer required')
    if mailer is None and 'email' in methods:
        if real_mail=='directmail':
            if TEST_MAILER_ENV in environ:raise ValueError('one formal sign-in mailer required')
            from cj_auth.directmail import DirectMail
            if any(name not in environ for name in DIRECTMAIL_ENV):
                raise ValueError('explicit DirectMail credentials required')
            mailer=DirectMail(*(environ[name] for name in DIRECTMAIL_ENV))
        elif hk or environ.get(TEST_MAILER_ENV)!='log':
            raise ValueError('formal sign-in mailer unavailable')
        else:
            mailer=LogMailer()
    if connect is None:
        uri=environ.get(DATABASE_ENV)
        if not uri:raise ValueError('explicit signin worker database required')
        # Bounded waits: the signer socket serves one request at a time (P2 review P2-3).
        connect=lambda:psycopg.connect(uri,autocommit=False,connect_timeout=3,
                                       options='-c lock_timeout=3000 -c statement_timeout=5000')
    configuration=core.Configuration(methods,admission,frozenset(allowlist),
                                     _key(environ,IDENTITY_KEY_ENV),_key(environ,CODE_KEY_ENV),profiles)
    log=lambda line:print(line,file=sys.stderr,flush=True)
    return core.FormalSignin(configuration,connect,mailer,log=log)


_FORMAL_ACCOUNT="""SELECT demo_invite_digest,
    floor(extract(epoch FROM demo_invite_expires_at))::bigint,demo_session_floor
    FROM public.cj_message_scope WHERE scope=%s AND demo_invite_digest IS NULL AND demo_revoked_at IS NULL
    AND demo_invite_expires_at>clock_timestamp() AND public.cj_account_scope_current(scope)
    AND EXISTS (SELECT 1 FROM public.cj_message_context_profile p
        WHERE p.scope=cj_message_scope.scope AND p.version='message-travel.1') FOR SHARE"""


def _session(runtime,scope):
    """Sign ACCOUNT-session.1 for a bound pool account through the Demo row (expiry, floor, revocation)."""
    from . import demo_login
    subject=scope.rpartition(':')[2]
    if scope!=scope_for(ISSUER,subject) or subject not in runtime.demo_subjects:
        print('ACCOUNT_POOL_SUBJECT_NOT_LISTED',file=sys.stderr,flush=True)
        return None
    with runtime.database().connect(scope) as connection:
        row=connection.execute(_FORMAL_ACCOUNT,(scope,)).fetchone()
        if row is None:return None
        return demo_login._grant(runtime,subject,row,SESSION_VERSION)


def renew_account(runtime,formal,principal,row):
    """Renewal of a formal account (Demo row without an invitation digest)."""
    from . import demo_login
    if formal is None or principal.issued_at<row[2]:return None
    scope=scope_for(ISSUER,principal.subject)
    if not formal.account_active(scope):return None
    return demo_login._grant(runtime,principal.subject,row,SESSION_VERSION,parent_expires_at=principal.expires_at)


def is_command(value):
    return type(value) is dict and value.get('version') in (NONCE_VERSION,EMAIL_VERSION,SIGNIN_VERSION)


def command(runtime,formal,value):
    """One signer-socket command -> {'outcome': ..., ...}. ValueError means a malformed command."""
    from cj_auth import formal_signin as core
    if formal is None:return dict(outcome='unavailable')
    version=value['version']
    try:
        if version==NONCE_VERSION and value.keys()=={'version','method'}:
            return dict(outcome='nonce',**formal.issue_nonce(value['method']))
        if version==EMAIL_VERSION and value.keys()=={'version','email','language'}:
            return dict(outcome='challenge',**formal.email_challenge(value['email'],value['language']))
        if version==SIGNIN_VERSION and value.get('method') in core.PROVIDERS \
                and value.keys()=={'version','method','nonce_id','nonce','id_token'}:
            scope=formal.sign_in_token(value['method'],value['nonce_id'],value['nonce'],value['id_token'])
        elif version==SIGNIN_VERSION and value.get('method') in ('email','link') \
                and value.keys()=={'version','method','challenge_id','code'}:
            scope=formal.sign_in_code(value['method'],value['challenge_id'],value['code'])
        else:
            raise ValueError('explicit formal sign-in command required')
    except core.Denied:return dict(outcome='denied')
    except core.NotOpen:return dict(outcome='not_open')
    except core.LinkRequired as link:return dict(outcome='link',challenge_id=link.challenge_id,expires_at=link.expires_at)
    except core.Unavailable:return dict(outcome='unavailable')
    grant=_session(runtime,scope)
    return dict(outcome='grant',grant=grant) if grant is not None else dict(outcome='unavailable')


# API ---------------------------------------------------------------------------------------------
def _ask(line):
    from . import demo_login
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as channel:
        channel.settimeout(15)  # provider checks and pool claims take longer than an invitation lookup
        channel.connect(str(demo_login.SOCKET))
        channel.sendall(line.encode('ascii')+b'\n')
        with channel.makefile('rb') as response:
            raw=response.readline(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE or not raw.endswith(b'\n'):
        raise ValueError('bounded signer response required')
    value=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate signer field'))
    if type(value) is not dict or set(value)!={'formal'} or type(value['formal']) is not dict:
        raise ValueError('formal signer unavailable')
    answer=value['formal']
    if (answer.get('outcome') not in _ANSWER_KEYS or set(answer)!=_ANSWER_KEYS[answer['outcome']]
            or any(type(v) is not str for k,v in answer.items() if k!='grant')):
        raise ValueError('formal signer unavailable')
    if answer['outcome']=='grant':
        grant=answer.get('grant')
        if (set(answer)!={'outcome','grant'} or type(grant) is not dict
                or set(grant)!={'version','access_token','subject','expires_at'}
                or grant['version']!=SESSION_VERSION or any(type(v) is not str for v in grant.values())):
            raise ValueError('explicit account session required')
    return answer


def register_formal_signin(app,*,throttle,failure,read_command,environ=os.environ):
    """Registers nothing when the feature is off; the paths then answer 404."""
    methods=enabled_methods(environ)
    if not methods:return

    def invalid(request):
        return failure(request,400,'INVALID_INPUT','Invalid request','请求无效')

    def unavailable(request,*,retry=False):
        response=failure(request,503,'ACCOUNT_SIGNIN_UNAVAILABLE','Sign-in is temporarily unavailable','登录服务暂不可用')
        if retry:
            from .login_throttle import CLIENT_WINDOW
            response.headers['Retry-After']=str(CLIENT_WINDOW)
        return response

    async def forward(request,value,*,granted):
        from .login_throttle import client_key
        ticket=throttle.reserve(client_key(request.headers),short=False)
        if ticket is None:return unavailable(request,retry=True)
        try:answer=await run_in_threadpool(_ask,json.dumps(value,separators=(',',':'),ensure_ascii=True))
        except (OSError,ValueError):
            throttle.release(ticket)
            return unavailable(request)
        outcome=answer['outcome']
        if outcome=='unavailable':
            throttle.release(ticket)
            return unavailable(request)
        if outcome in granted:
            throttle.release(ticket)
            body={k:v for k,v in answer.items() if k!='outcome'} if outcome!='grant' else answer['grant']
            if outcome=='nonce':body=dict(version=NONCE_VERSION,**body)
            if outcome=='challenge':body=dict(version=EMAIL_VERSION,**body)
            return JSONResponse(body,status_code=202 if outcome=='challenge' else 200,
                                headers={'Cache-Control':'no-store'})
        if outcome=='denied':
            return failure(request,401,'ACCOUNT_SIGNIN_DENIED','Sign-in failed','登录失败')
        if outcome=='not_open':
            return failure(request,403,'ACCOUNT_SIGNIN_NOT_OPEN','Sign-up is not open yet','暂未开放注册',
                           category='access',outcome='failed')
        if outcome=='link':
            response=failure(request,409,'ACCOUNT_LINK_REQUIRED','Enter the code sent to your email to link this sign-in',
                             '请输入发到你邮箱的验证码以关联此登录方式',category='access',outcome='failed')
            body=json.loads(response.body)
            body.update(challenge_id=answer['challenge_id'],expires_at=answer['expires_at'])
            return JSONResponse(body,status_code=409,headers={'Cache-Control':'no-store'})
        return unavailable(request)

    @app.get('/v2/account-signin-options')
    async def options(request:Request):
        if request.scope['query_string']:return invalid(request)
        return JSONResponse(dict(version=OPTIONS_VERSION,methods=list(methods)),headers={'Cache-Control':'no-store'})

    @app.post('/v2/account-signin-nonces')
    async def nonces(request:Request):
        try:
            value=await read_command(request,NONCE_VERSION,{'version','method'},MAX_REQUEST)
            if value['method'] not in ('apple','google') or value['method'] not in methods:raise ValueError('method')
        except (BodyError,ValueError,UnicodeError,KeyError,TypeError):return invalid(request)
        return await forward(request,value,granted={'nonce'})

    @app.post('/v2/account-email-challenges')
    async def email(request:Request):
        try:
            value=await read_command(request,EMAIL_VERSION,{'version','email','language'},MAX_REQUEST)
            if ('email' not in methods or type(value['email']) is not str or not 1<=len(value['email'])<=254
                    or value['language'] not in ('en','zh')):
                raise ValueError
            from cj_auth.formal_signin import normalize_email
            normalize_email(value['email'])  # an address shape is 400 here, never 503 (P2 review P3-1)
        except (BodyError,ValueError,UnicodeError,KeyError,TypeError):return invalid(request)
        return await forward(request,value,granted={'challenge'})

    @app.post('/v2/account-sessions')
    async def sessions(request:Request):
        try:
            raw=await read_command(request,SIGNIN_VERSION,None,MAX_REQUEST)
            method=raw.get('method')
            if method in ('apple','google'):
                if (method not in methods or raw.keys()!={'version','method','nonce_id','nonce','id_token'}
                        or type(raw['nonce_id']) is not str or ID.fullmatch(raw['nonce_id']) is None
                        or type(raw['nonce']) is not str or NONCE.fullmatch(raw['nonce']) is None
                        or type(raw['id_token']) is not str or JWT.fullmatch(raw['id_token']) is None):
                    raise ValueError
            elif method in ('email','link'):
                if (method=='email' and 'email' not in methods or raw.keys()!={'version','method','challenge_id','code'}
                        or type(raw['challenge_id']) is not str or ID.fullmatch(raw['challenge_id']) is None
                        or type(raw['code']) is not str or CODE.fullmatch(raw['code']) is None):
                    raise ValueError
            else:raise ValueError
        except (BodyError,ValueError,UnicodeError,KeyError,TypeError):return invalid(request)
        return await forward(request,raw,granted={'grant'})
