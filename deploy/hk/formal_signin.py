"""Formal sign-in routes and signer commands (contracts ACCOUNT-SIGNIN@1 and @1.1, ADR-0011, ADR-0013, #1883, #2540).

API side: four routes, registered only when CJ_FORMAL_SIGNIN_METHODS is non-empty (otherwise every path
answers 404 like an unknown path). They validate shape and forward one command line over the existing
private signer socket (demo_login.SOCKET); nothing here touches the database or a key.

Worker side: `load_worker` builds cj_auth.formal_signin.FormalSignin from the worker's own secrets (the
cj_signin_worker connection and the two HMAC keys). `command` answers one socket line; a session is signed
with the existing worker key and Demo rules (demo_login._grant), version ACCOUNT-session.1.

Password (@1.1): `password` and `password-setup` go to a second private socket (password.sock, same directory) served
by `password_lane`: one hashing thread, at most LANE_WAITING more waiting, anything beyond answered unavailable at
once, so scrypt never holds up the signer socket (ADR-0013 section 8). The API never logs, returns or keeps a password.
"""
import base64
import json
import os
import queue
import re
import socket
from socketserver import StreamRequestHandler,UnixStreamServer
import stat
import sys
import threading
import time
from contextlib import contextmanager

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
WEB_AUDIENCE_ENV={'apple':'CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE','google':'CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE'}
# ADR-0017 section 4: site-wide caps over 24 hours, worker.env only. Absent keeps the code's values (20 new accounts,
# 300 code mails); present must be a plain decimal within the core's bounds, otherwise the worker refuses to start.
DAILY_ENV={'daily_accounts':'CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS','daily_mails':'CJ_FORMAL_SIGNIN_DAILY_MAILS'}
# Local development only: a JWKS document standing in for Apple/Google. Refused on hk-beta.
TEST_JWKS_ENV='CJ_FORMAL_SIGNIN_TEST_JWKS_JSON'
TEST_MAILER_ENV='CJ_FORMAL_SIGNIN_TEST_MAILER'
# #1883 real email codes: Aliyun DirectMail (Singapore), worker.env only. The switch is off unless it says
# 'directmail'; the three credentials are read only then. JT creates and writes them himself.
MAILER_ENV='CJ_FORMAL_SIGNIN_MAILER'
DIRECTMAIL_ENV=('CJ_DIRECTMAIL_ACCESS_KEY_ID','CJ_DIRECTMAIL_ACCESS_KEY_SECRET','CJ_DIRECTMAIL_ACCOUNT_NAME')
# #2408 Apple token revocation at deletion (CLEANUP-API@1.1), worker.env only, all four or none; read only while
# `apple` is enabled. JT writes the private key (the .p8 PEM, base64) and the 32-byte sealing key himself.
APPLE_TEAM_ENV='CJ_FORMAL_SIGNIN_APPLE_TEAM_ID'
APPLE_KEY_ID_ENV='CJ_FORMAL_SIGNIN_APPLE_KEY_ID'
APPLE_PRIVATE_KEY_ENV='CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64'
REVOCATION_KEY_ENV='CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64'
REVOCATION_ENV=(APPLE_TEAM_ENV,APPLE_KEY_ID_ENV,APPLE_PRIVATE_KEY_ENV,REVOCATION_KEY_ENV)

OPTIONS_VERSION='ACCOUNT-signin-options.1'
NONCE_VERSION='ACCOUNT-signin-nonce.1'
EMAIL_VERSION='ACCOUNT-email-challenge.1'
SIGNIN_VERSION='ACCOUNT-signin.1'
SESSION_VERSION='ACCOUNT-session.1'
REVOCATION_VERSION='ACCOUNT-apple-revocation.1'
REVOCATION_WAIT=5  # seconds the API waits for the signer to queue a code; the deletion never waits on Apple
ORDER=('apple','google','email','password')
CODE_METHODS=('email','password')  # either one opens the email-challenge route
PASSWORD_METHODS=('password','password-setup')
MAX_REQUEST=4096
PASSWORD_MAX_REQUEST=8192  # a password of 256 code points fits even when every one is \u-escaped
PASSWORD_MAX_CHARS=256
PASSWORD_SOCKET_NAME='password.sock'
LANE_WORKERS=1  # one scrypt (128 MiB) at a time
LANE_WAITING=4
LANE_MAX_WAIT=8  # seconds a request may wait before it starts; then unavailable (API socket timeout is 15)
FLOOR_WAIT=2  # floor is the database second + 1, so about 1 s; the extra second only absorbs clock skew (then 503)
MAX_RESPONSE=4096
ID=re.compile(r'[A-Za-z0-9_-]{22,64}')
NONCE=re.compile(r'[A-Za-z0-9_-]{43}')
CODE=re.compile(r'[0-9]{6}')
JWT=re.compile(r'[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+')
# Exact answer shapes from the worker (P2 review P3-2).
_ANSWER_KEYS={'grant':{'outcome','grant'},'nonce':{'outcome','nonce_id','nonce','expires_at'},
              'challenge':{'outcome','challenge_id','expires_at'},'link':{'outcome','challenge_id','expires_at'},
              'denied':{'outcome'},'not_open':{'outcome'},'unavailable':{'outcome'},'queued':{'outcome'},
              'password_rejected':{'outcome','password_rule'}}
PASSWORD_RULES=('length','common','email')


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
        audience=environ.get(AUDIENCE_ENV[provider],'')
        if TEST_JWKS_ENV in environ:
            if hk:raise ValueError('test provider refused on hk-beta')
            keys=_test_keys(environ[TEST_JWKS_ENV])
        else:
            from cj_auth.provider_keys import ProviderKeys
            if not audience:raise ValueError('explicit provider audience required')
            keys=ProviderKeys(provider,audience)  # the provider's published key set, warmed off the signer lock
        profiles[provider]=core.ProviderProfile(provider,audience,keys,web_audience=environ.get(WEB_AUDIENCE_ENV[provider]))
    log=lambda line:print(line,file=sys.stderr,flush=True)
    real_mail=environ.get(MAILER_ENV,'')
    if real_mail not in ('','directmail'):raise ValueError('explicit formal sign-in mailer required')
    # A configured mailer is built for every method set: Apple/Google need it for link codes (@1.1 Gate). Codes for
    # email/password require one; with only Apple/Google and none, a link code answers unavailable instead of 409.
    if mailer is None:
        if real_mail=='directmail':
            if TEST_MAILER_ENV in environ:raise ValueError('one formal sign-in mailer required')
            from cj_auth.directmail import DirectMail
            if any(name not in environ for name in DIRECTMAIL_ENV):
                raise ValueError('explicit DirectMail credentials required')
            mailer=DirectMail(*(environ[name] for name in DIRECTMAIL_ENV),log=log)
        elif not hk and environ.get(TEST_MAILER_ENV)=='log':
            mailer=LogMailer()
        elif any(m in methods for m in CODE_METHODS):
            raise ValueError('formal sign-in mailer unavailable')
    # A hand-written sample list (source: sample) is for tests only: a deployment refuses `password` with it.
    if 'password' in methods and hk and core.common_passwords()[0]=='sample':
        raise ValueError('approved common-password list required')
    if connect is None:
        uri=environ.get(DATABASE_ENV)
        if not uri:raise ValueError('explicit signin worker database required')
        # Bounded waits: the signer socket serves one request at a time (P2 review P2-3).
        connect=lambda:psycopg.connect(uri,autocommit=False,connect_timeout=3,
                                       options='-c lock_timeout=3000 -c statement_timeout=5000')
    daily={}
    for field,name in DAILY_ENV.items():
        if name not in environ:continue
        if re.fullmatch('[1-9][0-9]{0,5}',environ[name]) is None:raise ValueError('explicit formal sign-in daily cap required')
        daily[field]=int(environ[name])
    from .configuration import account_roster_enabled
    from cj_usage.authorization_deadlines import deadline
    roster_on=account_roster_enabled(environ)
    configuration=core.Configuration(methods,admission,frozenset(allowlist),
                                     _key(environ,IDENTITY_KEY_ENV),_key(environ,CODE_KEY_ENV),profiles,
                                     dynamic_accounts=roster_on,
                                     account_expires_at=deadline('hk_demo') if roster_on else None,**daily)
    formal=core.FormalSignin(configuration,connect,mailer,log=log)
    formal.apple_revocation=load_revocation(environ,methods,profiles,configuration,connect,log)
    return formal


def load_revocation(environ,methods,profiles,configuration,connect,log,*,transport=None):
    """#2408: None while `apple` is off or none of the four names is set; the service, or ValueError."""
    if 'apple' not in methods:return None
    present=[name for name in REVOCATION_ENV if name in environ]
    if not present:return None
    if len(present)!=len(REVOCATION_ENV):raise ValueError('explicit Apple revocation configuration required')
    from cj_auth.apple_revocation import AppleClient,Revocation,Sealer
    key=_key(environ,REVOCATION_KEY_ENV)
    if len(key)!=32 or key in (configuration.identity_key,configuration.code_key):
        raise ValueError('explicit Apple revocation key required')
    client=AppleClient(environ[APPLE_TEAM_ENV],environ[APPLE_KEY_ID_ENV],_key(environ,APPLE_PRIVATE_KEY_ENV),
                       profiles['apple'].audience,transport=transport)
    return Revocation(client,Sealer(key),connect,log=log)


@contextmanager
def revocation_service(formal):
    """The revocation threads while the signer socket runs; nothing when revocation is not configured."""
    service=getattr(formal,'apple_revocation',None)
    if service is None:
        yield None
        return
    with service.running():
        yield service


_FORMAL_ACCOUNT="""SELECT demo_invite_digest,
    floor(extract(epoch FROM demo_invite_expires_at))::bigint,demo_session_floor
    FROM public.cj_message_scope WHERE scope=%s AND demo_invite_digest IS NULL AND demo_revoked_at IS NULL
    AND demo_invite_expires_at>clock_timestamp() AND public.cj_account_scope_current(scope)
    AND EXISTS (SELECT 1 FROM public.cj_message_context_profile p
        WHERE p.scope=cj_message_scope.scope AND p.version='message-travel.1') FOR SHARE"""


def _session(runtime,scope,formal=None):
    """Sign ACCOUNT-session.1 for a bound pool or active cj_account row through the Demo row (expiry, floor, revocation)."""
    from . import demo_login
    from .configuration import account_roster_enabled
    subject=scope.rpartition(':')[2]
    if scope!=scope_for(ISSUER,subject):
        print('ACCOUNT_POOL_SUBJECT_NOT_LISTED',file=sys.stderr,flush=True)
        return None
    if subject not in runtime.demo_subjects:
        if not account_roster_enabled() or formal is None or not formal.account_active(scope):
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
    return type(value) is dict and value.get('version') in (NONCE_VERSION,EMAIL_VERSION,SIGNIN_VERSION,REVOCATION_VERSION)


def password_command(runtime,formal,value):
    """One password-lane command -> {'outcome': ...}. ValueError means a malformed command. Never echoes a password."""
    from cj_auth import formal_signin as core
    if formal is None:return dict(outcome='unavailable')
    if type(value) is not dict or value.get('version')!=SIGNIN_VERSION:
        raise ValueError('explicit password command required')
    method=value.get('method')
    try:
        if method=='password' and value.keys()=={'version','method','email','password'}:
            scope=formal.sign_in_password(value['email'],value['password'])
        elif method=='password-setup' and value.keys()=={'version','method','challenge_id','code','password'}:
            scope,floor=formal.password_setup(value['challenge_id'],value['code'],value['password'])
            # Every older session has iat < floor; the new one is signed only once this clock reaches it.
            deadline=time.monotonic()+FLOOR_WAIT
            while time.time()<floor:
                if time.monotonic()>=deadline:return dict(outcome='unavailable')
                time.sleep(0.02)
        else:
            raise ValueError('explicit password command required')
    except core.PasswordRejected as rejected:return dict(outcome='password_rejected',password_rule=rejected.rule)
    except core.Denied:return dict(outcome='denied')
    except core.NotOpen:return dict(outcome='not_open')
    except core.Unavailable:return dict(outcome='unavailable')
    grant=_session(runtime,scope,formal=formal)
    return dict(outcome='grant',grant=grant) if grant is not None else dict(outcome='unavailable')


_BUSY=json.dumps(dict(formal=dict(outcome='unavailable')),separators=(',',':')).encode('ascii')+b'\n'


WARM_EVERY=1800  # seconds; the key set lives 3600 s and may refresh after 300 s, so the signer rarely fetches


@contextmanager
def provider_warmup(formal,*,every=WARM_EVERY):
    """Keeps Apple/Google key sets fresh from a daemon thread, so the single-threaded signer (SIGNER_LOCK) does not
    wait on a fetch (C8 review). Nothing to do when formal sign-in is off or no provider method is enabled."""
    profiles={} if formal is None else getattr(formal.c,'profiles',{})
    keys=[p.keys for p in profiles.values() if hasattr(p.keys,'warm')]
    if not keys:
        yield
        return
    stop=threading.Event()

    def loop():
        while True:
            for item in keys:
                try:item.warm()
                except Exception:pass  # bounded fetch; a failure leaves the signer's own refresh in place
            if stop.wait(every):return

    thread=threading.Thread(target=loop,name='provider-key-warmup',daemon=True)
    thread.start()
    try:yield
    finally:
        stop.set()
        thread.join(timeout=5)


@contextmanager
def password_lane(runtime,formal,root,*,workers=LANE_WORKERS,waiting=LANE_WAITING,max_wait=LANE_MAX_WAIT):
    """The private password socket (ADR-0013 section 8); nothing when `password` is off."""
    if formal is None or 'password' not in formal.c.methods:
        yield None
        return
    path=root/PASSWORD_SOCKET_NAME
    slots=threading.BoundedSemaphore(workers+waiting)
    work=queue.Queue()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            try:
                raw=self.rfile.readline(PASSWORD_MAX_REQUEST+1)
                if not raw.endswith(b'\n') or len(raw)>PASSWORD_MAX_REQUEST:raise ValueError('bounded command')
                value=json.loads(raw[:-1].decode('ascii'),
                                 object_pairs_hook=reject_duplicates(ValueError,'duplicate password field'))
                answer=dict(formal=password_command(runtime,formal,value))
            except Exception:  # noqa: BLE001 - never a traceback, never the line
                answer=dict(formal=dict(outcome='unavailable'))
            try:self.wfile.write(json.dumps(answer,separators=(',',':')).encode('ascii')+b'\n')
            except OSError:pass

    class Lane(UnixStreamServer):
        def process_request(self,request,client_address):
            if not slots.acquire(blocking=False):  # full: answer at once, never queue without bound
                try:request.sendall(_BUSY)
                except OSError:pass
                self.shutdown_request(request)
                return
            work.put((request,client_address,time.monotonic()))

    def run(server):
        while (item:=work.get()) is not None:
            request,client_address,since=item
            try:
                if time.monotonic()-since>max_wait:request.sendall(_BUSY)
                else:server.finish_request(request,client_address)
            except Exception:  # noqa: BLE001 - one broken request never stops the lane
                pass
            finally:
                server.shutdown_request(request)
                slots.release()

    if path.exists() or path.is_symlink():
        meta=path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid!=os.getuid():
            raise ValueError('original password socket required')
        path.unlink()
    with Lane(str(path),Handler) as server:
        path.chmod(0o600)
        threads=[threading.Thread(target=run,args=(server,),daemon=True,name=f'g2c-password-{n}') for n in range(workers)]
        accept=threading.Thread(target=server.serve_forever,daemon=True,name='g2c-password-accept')
        for thread in (*threads,accept):thread.start()
        try:yield path
        finally:
            server.shutdown()
            accept.join()
            for _ in threads:work.put(None)
            for thread in threads:thread.join()
            path.unlink()


def command(runtime,formal,value):
    """One signer-socket command -> {'outcome': ..., ...}. ValueError means a malformed command."""
    from cj_auth import formal_signin as core
    if formal is None:return dict(outcome='unavailable')
    version=value['version']
    if version==REVOCATION_VERSION:
        if value.keys()!={'version','code'}:raise ValueError('explicit revocation command required')
        service=getattr(formal,'apple_revocation',None)
        return dict(outcome='queued' if service is not None and service.submit(value['code']) else 'unavailable')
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
    grant=_session(runtime,scope,formal=formal)
    return dict(outcome='grant',grant=grant) if grant is not None else dict(outcome='unavailable')


# API ---------------------------------------------------------------------------------------------
def _ask(line,*,password=False,timeout=15):
    from . import demo_login
    path=demo_login.SOCKET.parent/PASSWORD_SOCKET_NAME if password else demo_login.SOCKET
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as channel:
        channel.settimeout(timeout)  # 15: provider checks and pool claims take longer than an invitation lookup
        channel.connect(str(path))
        try:channel.sendall(line.encode('ascii')+b'\n')
        except BrokenPipeError:
            if not password:raise
            # A full password lane answers "busy" and closes without reading: the answer is still there to read.
        with channel.makefile('rb') as response:
            raw=response.readline(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE or not raw.endswith(b'\n'):
        raise ValueError('bounded signer response required')
    value=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate signer field'))
    if type(value) is not dict or set(value)!={'formal'} or type(value['formal']) is not dict:
        raise ValueError('formal signer unavailable')
    answer=value['formal']
    if (answer.get('outcome') not in _ANSWER_KEYS or set(answer)!=_ANSWER_KEYS[answer['outcome']]
            or any(type(v) is not str for k,v in answer.items() if k!='grant')
            or answer['outcome']=='password_rejected' and answer['password_rule'] not in PASSWORD_RULES):
        raise ValueError('formal signer unavailable')
    if answer['outcome']=='grant':
        grant=answer.get('grant')
        if (set(answer)!={'outcome','grant'} or type(grant) is not dict
                or set(grant)!={'version','access_token','subject','expires_at'}
                or grant['version']!=SESSION_VERSION or any(type(v) is not str for v in grant.values())):
            raise ValueError('explicit account session required')
    return answer


def forward_apple_revocation(code):
    """API, after a confirmed deletion (CLEANUP-API@1.1): hands the code to the worker; 'queued' or 'unavailable'.
    Raises OSError/ValueError when the signer cannot be reached; callers ignore every outcome."""
    line=json.dumps(dict(version=REVOCATION_VERSION,code=code),separators=(',',':'),ensure_ascii=True)
    return _ask(line,timeout=REVOCATION_WAIT)['outcome']


def register_formal_signin(app,*,throttle,failure,read_command,environ=os.environ,password_throttle=None):
    """Registers nothing when the feature is off; the paths then answer 404."""
    methods=enabled_methods(environ)
    if not methods:return
    if password_throttle is None:  # its own budget: mistyped passwords never stop the other methods (ADR-0013 s.7)
        from .login_throttle import Throttle
        password_throttle=Throttle.for_formal_signin()

    def invalid(request):
        return failure(request,400,'INVALID_INPUT','Invalid request','请求无效')

    def unavailable(request,*,retry=False):
        response=failure(request,503,'ACCOUNT_SIGNIN_UNAVAILABLE','Sign-in is temporarily unavailable','登录服务暂不可用')
        if retry:
            from .login_throttle import CLIENT_WINDOW
            response.headers['Retry-After']=str(CLIENT_WINDOW)
        return response

    async def forward(request,value,*,granted,password=False):
        from .login_throttle import client_key
        budget=password_throttle if password else throttle
        ticket=budget.reserve(client_key(request.headers),short=False)
        if ticket is None:return unavailable(request,retry=True)
        try:answer=await run_in_threadpool(_ask,json.dumps(value,separators=(',',':'),ensure_ascii=True),
                                           password=password)
        except (OSError,ValueError):
            budget.release(ticket)
            return unavailable(request)
        outcome=answer['outcome']
        if outcome=='unavailable':
            budget.release(ticket)
            return unavailable(request)
        if outcome in granted:
            budget.release(ticket)
            body={k:v for k,v in answer.items() if k!='outcome'} if outcome!='grant' else answer['grant']
            if outcome=='nonce':body=dict(version=NONCE_VERSION,**body)
            if outcome=='challenge':body=dict(version=EMAIL_VERSION,**body)
            return JSONResponse(body,status_code=202 if outcome=='challenge' else 200,
                                headers={'Cache-Control':'no-store'})
        if outcome=='password_rejected':  # a rule, not a guess: the budget is not spent
            budget.release(ticket)
            response=failure(request,400,'ACCOUNT_PASSWORD_REJECTED','Choose a different password','请换一个密码')
            body=json.loads(response.body)
            body.update(password_rule=answer['password_rule'])
            return JSONResponse(body,status_code=400,headers={'Cache-Control':'no-store'})
        if outcome=='denied':
            return failure(request,401,'ACCOUNT_SIGNIN_DENIED','Sign-in failed','登录失败')
        if outcome=='not_open':
            return failure(request,403,'ACCOUNT_SIGNIN_NOT_OPEN','Sign-up is not open yet','暂未开放注册',
                           category='access',outcome='failed')
        if outcome=='link':
            # #A01 P1-01: legitimate account-linking flow is not a credential guess; release ticket.
            budget.release(ticket)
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
            if (not any(m in methods for m in CODE_METHODS) or type(value['email']) is not str
                    or not 1<=len(value['email'])<=254):
                raise ValueError
            from cj_auth.directmail import normalize_language
            from cj_auth.formal_signin import normalize_email
            normalize_email(value['email'])  # an address shape is 400 here, never 503 (P2 review P3-1)
            value=dict(value,language=normalize_language(value['language']))
        except (BodyError,ValueError,UnicodeError,KeyError,TypeError):return invalid(request)
        return await forward(request,value,granted={'challenge'})

    @app.post('/v2/account-sessions')
    async def sessions(request:Request):
        try:
            raw,size=await read_command(request,SIGNIN_VERSION,None,PASSWORD_MAX_REQUEST,size=True)
            method=raw.get('method')
            if method not in PASSWORD_METHODS and size>MAX_REQUEST:raise ValueError  # @1 bodies keep 4096
            if method in PASSWORD_METHODS:
                from cj_auth.formal_signin import normalize_email
                fields=({'version','method','email','password'} if method=='password'
                        else {'version','method','challenge_id','code','password'})
                if ('password' not in methods or raw.keys()!=fields
                        or type(raw['password']) is not str or not 1<=len(raw['password'])<=PASSWORD_MAX_CHARS):
                    raise ValueError
                if method=='password':
                    if type(raw['email']) is not str or not 1<=len(raw['email'])<=254:raise ValueError
                    normalize_email(raw['email'])  # an address shape is 400, as for email challenges
                elif (type(raw['challenge_id']) is not str or ID.fullmatch(raw['challenge_id']) is None
                        or type(raw['code']) is not str or CODE.fullmatch(raw['code']) is None):
                    raise ValueError
                password=True
            elif method in ('apple','google'):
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
            if method not in PASSWORD_METHODS:password=False
        except (BodyError,ValueError,UnicodeError,KeyError,TypeError):return invalid(request)
        return await forward(request,raw,granted={'grant'},password=password)
