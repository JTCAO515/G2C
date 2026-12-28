"""Root-installed OSS authority, append-only consumption, no implicit new quota.

Approval is a root-owned read-only host file outside runtime's writable control.
The recovery signer can record consumption, never install the fee authority.
Approved terms (end, request limit, paid hold cap) come from the reviewed
``oss_allowance_terms.json`` (#1716); every end is also in the deadline config.
A root renewal that moves the authority to a later approved term keeps the
original counter: records bound to the same authority under an earlier term
stay valid, so a renewal never opens a new allowance or resets usage.
"""
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from cj_strict_json import reject_duplicates
from cj_usage.authorization_deadlines import approved_utc_texts
from . import checkpoint
from .configuration import authorization

GIB=1024**3
# Codex T02 + P0-2: proactive read-only dual-package recovery download headroom reserve (never mutates signed counters).
# Each downloaded file runs ACL + HEAD (verified content_length) + GET = 3 requests; 2 packages * 2 files = 12 requests.
DUAL_RECOVERY_RESERVED_REQUESTS=12
DUAL_RECOVERY_RESERVED_BYTES=130*1024*1024
# Request kinds a signed intent may carry. Object kinds name one backup object; the bucket kind names only the fixed
# bucket (#659 GetBucketVersioning). An image without 'versioning' refuses a ledger that holds one, so the daily
# backup image (backup.image) must carry this code before the first bucket-level request is made.
OBJECT_KINDS=('head','acl','put','get')
BUCKET_KINDS=('versioning',)
KINDS=OBJECT_KINDS+BUCKET_KINDS
ROOT=Path('/control/oss-quota')
AUTHORITY=Path('/run/authorizations/oss.json')
APPROVED_EXPIRIES=approved_utc_texts('oss_backup')
TERMS_PATH=Path(__file__).with_name('oss_allowance_terms.json')


def load_terms(path=TERMS_PATH):
    data=json.loads(path.read_bytes(),object_pairs_hook=reject_duplicates(ValueError,'duplicate_OSS_term'))
    if type(data) is not dict or set(data)!={'version','terms'} or data['version']!='g2c-beta-oss-allowance-terms.1':
        raise ValueError('OSS_terms_invalid')
    terms=[]
    for item in data['terms'] if type(data['terms']) is list else ():
        if (type(item) is not dict or set(item)!={'expires_at','request_limit','paid_hold_limit_fen','approval'}
                or item['expires_at'] not in APPROVED_EXPIRIES or type(item['approval']) is not str or not item['approval']
                or any(type(item[k]) is not int or not 1<=item[k]<=100000 for k in ('request_limit','paid_hold_limit_fen'))):
            raise ValueError('OSS_terms_invalid')
        terms.append((item['expires_at'],item['request_limit'],item['paid_hold_limit_fen']))
    if (not terms or len(set(terms))!=len(terms) or terms[-1][0]!=APPROVED_EXPIRIES[-1]
            or any(APPROVED_EXPIRIES.index(a[0])>APPROVED_EXPIRIES.index(b[0]) or a[1]>b[1] or a[2]>b[2]
                   for a,b in zip(terms,terms[1:]))):
        raise ValueError('OSS_terms_must_only_grow')
    return tuple(terms)


TERMS=load_terms()


def term_fields(term,mode):
    end,requests,hold=term
    return dict(expires_at=end,request_limit=requests,hold_limit_fen=hold if mode=='paid_capped' else 0)


def require_persistent_control():
    control=Path('/control');info=control.lstat()
    if (os.getuid()!=10001 or not stat.S_ISDIR(info.st_mode) or info.st_uid!=10001
            or stat.S_IMODE(info.st_mode)!=0o755):raise ValueError('owned_OSS_control_required')
    mounted=authority=False
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        fields,_,filesystem=line.partition(' - ');parts=fields.split();kind=filesystem.split()[0]
        if parts[4]=='/control/oss-quota' or parts[4].startswith('/control/oss-quota/'):
            raise ValueError('OSS_quota_submount_refused')
        if (parts[4]=='/control' and parts[3]=='/srv/g2c-beta/control' and 'rw' in parts[5].split(',')
                and kind in ('ext4','xfs','btrfs')):mounted=True
        if (parts[4]=='/run/authorizations' and parts[3]=='/srv/g2c-beta/authorizations' and 'ro' in parts[5].split(',')
                and kind in ('ext4','xfs','btrfs')):authority=True
    if not mounted or not authority:raise ValueError('persistent_control_and_readonly_root_authority_required')


def read_authority():
    descriptor=os.open(AUTHORITY,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(descriptor,'rb') as source:
        info=os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or stat.S_IMODE(info.st_mode)!=0o644:
            raise ValueError('root_owned_OSS_authority_required')
        raw=source.read(4097)
    if len(raw)>4096:raise ValueError('bounded_OSS_authority_required')
    return json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate_OSS_authority'))


def policy():
    value=read_authority()
    if (set(value)!={'version','mode','source','request_limit','byte_limit','hold_limit_fen','expires_at'}
            or value['version']!='g2c-beta-oss-authorization.1' or value['mode'] not in ('paid_capped','free_confirmed')
            or type(value['source']) is not str or not 1<=len(value['source'])<=1024
            or value['byte_limit']!=2*GIB
            or any(type(value[k]) is not int for k in ('request_limit','byte_limit','hold_limit_fen'))):
        raise ValueError('explicit_JT_OSS_allowance_required')
    current=[i for i,term in enumerate(TERMS) if all(value[k]==v for k,v in term_fields(term,value['mode']).items())]
    if len(current)!=1:raise ValueError('explicit_JT_OSS_allowance_required')
    if datetime.now(timezone.utc)>=datetime.fromisoformat(value['expires_at']):raise ValueError('OSS_allowance_expired')
    lineage=frozenset(identity({**value,**term_fields(term,value['mode'])}) for term in TERMS[:current[0]+1])
    return value,identity(value),lineage


def identity(value):return hashlib.sha256(checkpoint.canonical(value)).hexdigest()


def private(path,mode):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=mode:
        raise ValueError('private_original_OSS_budget_record_required')


def recovery_headroom_status(root=ROOT,*,min_requests=DUAL_RECOVERY_RESERVED_REQUESTS,min_bytes=DUAL_RECOVERY_RESERVED_BYTES,expected_dump_bytes=None):
    """Codex T02 + P0-2: strictly read-only check that remaining OSS quota preserves dual-package recovery headroom.

    NEVER modifies or resets signed usage.json or intents/. Checks remaining request count,
    reserved byte allowance (2 GiB cap), and paid_capped hold_limit_fen (1,300 fen) against
    the dual-package recovery download reserve (12 req = 2 pkgs * 2 files * [ACL+HEAD+GET],
    and >= 130 MiB or 2 * (expected_dump_bytes + 1 MiB) when current dump size is known).
    """
    from .oss_backup import DUMP_OBJECT_LIMIT,MANIFEST_OBJECT_LIMIT
    root=Path(root)
    if root.is_symlink():raise ValueError('original_OSS_quota_directory_required')
    if expected_dump_bytes is not None:
        if type(expected_dump_bytes) is not int or not 0<=expected_dump_bytes<=DUMP_OBJECT_LIMIT:
            raise ValueError('bounded_original_object_required')
        min_bytes=max(min_bytes,2*(expected_dump_bytes+MANIFEST_OBJECT_LIMIT))
    allowed,_,lineage=policy()
    private(root/'usage.json',0o600)
    state=checkpoint.verified(root/'usage.json')
    if (set(state)!={'version','authorization_sha256','requests','reserved_bytes','tip'}
            or state['version']!='g2c-beta-oss-usage.1' or state['authorization_sha256'] not in lineage):
        raise ValueError('original_OSS_usage_required')
    req_used=state['requests'];bytes_used=state['reserved_bytes']
    req_rem=allowed['request_limit']-req_used
    bytes_rem=allowed['byte_limit']-bytes_used
    paid=allowed['mode']=='paid_capped'
    cur_hold=2*req_used+(bytes_used*200+GIB-1)//GIB if paid else 0
    proj_req=req_used+min_requests;proj_bytes=bytes_used+min_bytes
    proj_hold=2*proj_req+(proj_bytes*200+GIB-1)//GIB if paid else 0
    reasons=[]
    if req_rem<min_requests:reasons.append('requests')
    if bytes_rem<min_bytes:reasons.append('bytes')
    if paid and proj_hold>allowed['hold_limit_fen']:reasons.append('hold_fen')
    return dict(
        recovery_headroom_ok=not reasons,
        reasons=tuple(reasons),
        requests_used=req_used,
        request_limit=allowed['request_limit'],
        remaining_requests=req_rem,
        reserved_bytes_used=bytes_used,
        byte_limit=allowed['byte_limit'],
        remaining_bytes=bytes_rem,
        current_hold_fen=cur_hold,
        projected_hold_fen=proj_hold,
        hold_limit_fen=allowed['hold_limit_fen'],
        required_requests=min_requests,
        required_bytes=min_bytes,
    )


class Client:
    def __init__(self,wrapped,*,root=ROOT):self.wrapped=wrapped;self.root=Path(root)

    def reserve(self,request,kind,*,byte_count=0):
        from .oss_backup import BUCKET,DUMP_OBJECT_LIMIT,object_limit
        authorization()
        if request.bucket!=BUCKET:raise ValueError('fixed_backup_bucket_required')
        if kind not in KINDS:raise ValueError('known_OSS_request_kind_required')
        # #659: the one bucket-level request (GetBucketVersioning) is counted like any other request, bound to the
        # fixed bucket alone and never to an object or bytes.
        if kind in BUCKET_KINDS:
            if getattr(request,'key',None) is not None:raise ValueError('bucket_level_request_has_no_object')
            maximum=0;target=dict(bucket=request.bucket)
        else:
            maximum=object_limit(request.key);target=dict(bucket=request.bucket,key=request.key)
        if type(byte_count) is not int or not 0<=byte_count<=maximum:raise ValueError('bounded_original_object_required')
        if self.root.is_symlink():raise ValueError('original_OSS_quota_directory_required')
        with checkpoint.lock(self.root):
            authorization();allowed,current,lineage=policy()
            directory=self.root.lstat();history=self.root/'intents'
            if (directory.st_uid!=os.getuid() or stat.S_IMODE(directory.st_mode)!=0o700 or history.is_symlink()
                    or history.stat().st_uid!=os.getuid() or stat.S_IMODE(history.stat().st_mode)!=0o700):
                raise ValueError('private_original_OSS_quota_required')
            private(self.root/'usage.json',0o600);state=checkpoint.verified(self.root/'usage.json')
            if (set(state)!={'version','authorization_sha256','requests','reserved_bytes','tip'}
                    or state['version']!='g2c-beta-oss-usage.1' or state['authorization_sha256'] not in lineage
                    or type(state['tip']) is not str or re.fullmatch('[0-9a-f]{64}',state['tip']) is None
                    or any(type(state[name]) is not int or not 0<=state[name]<=limit
                           for name,limit in (('requests',allowed['request_limit']),('reserved_bytes',2*GIB)))):
                raise ValueError('original_OSS_usage_required')
            expected={f'{i:06d}.json' for i in range(1,state['requests']+1)}
            if {p.name for p in history.iterdir()}!=expected:raise ValueError('HOLD_original_OSS_intents_differ')
            tip='0'*64;total=0
            for index in range(1,state['requests']+1):
                path=history/f'{index:06d}.json';private(path,0o400);intent=checkpoint.verified(path)
                if (set(intent)!={'version','authorization_sha256','sequence','previous','kind','object_sha256','bytes'}
                        or intent['version']!='g2c-beta-oss-intent.1' or intent['authorization_sha256'] not in lineage
                        or intent['sequence']!=index or intent['previous']!=tip or intent['kind'] not in KINDS
                        or type(intent['object_sha256']) is not str or re.fullmatch('[0-9a-f]{64}',intent['object_sha256']) is None
                        or type(intent['bytes']) is not int or not 0<=intent['bytes']<=DUMP_OBJECT_LIMIT):raise ValueError('HOLD_original_OSS_intent_invalid')
                total+=intent['bytes'];tip=hashlib.sha256(checkpoint.canonical(intent)).hexdigest()
            if total!=state['reserved_bytes'] or tip!=state['tip']:raise ValueError('HOLD_original_OSS_counter_regressed')
            count=state['requests']+1;size=total+byte_count
            hold=2*count+(size*200+GIB-1)//GIB if allowed['mode']=='paid_capped' else 0
            if count>allowed['request_limit'] or size>2*GIB or hold>allowed['hold_limit_fen']:raise ValueError('OSS_allowance_exhausted')
            intent=dict(version='g2c-beta-oss-intent.1',authorization_sha256=current,sequence=count,previous=tip,kind=kind,
                object_sha256=hashlib.sha256(checkpoint.canonical(target)).hexdigest(),bytes=byte_count)
            descriptor=os.open(history/f'{count:06d}.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o400)
            with os.fdopen(descriptor,'w') as output:
                json.dump(checkpoint.envelope(intent),output);output.flush();os.fsync(output.fileno())
            checkpoint.local.sync_directory(history)
            state.update(authorization_sha256=current,requests=count,reserved_bytes=size,tip=hashlib.sha256(checkpoint.canonical(intent)).hexdigest())
            checkpoint.atomic(self.root/'usage.json',state)
            self.before_send(current)
            return current

    @staticmethod
    def before_send(reserved):
        authorization();_,current,_=policy()
        if current!=reserved:raise ValueError('OSS_authority_changed_hold_retained')

    def head_object(self,request):
        identity=self.reserve(request,'head');self.before_send(identity)
        return self.wrapped.head_object(request)

    def get_object_acl(self,request):
        identity=self.reserve(request,'acl');self.before_send(identity)
        return self.wrapped.get_object_acl(request)

    def put_object(self,request):
        identity=self.reserve(request,'put',byte_count=request.content_length);self.before_send(identity)
        return self.wrapped.put_object(request)

    def get_bucket_versioning(self,request):
        identity=self.reserve(request,'versioning');self.before_send(identity)
        return self.wrapped.get_bucket_versioning(request)

    def get_object(self,request,*,expected_bytes=None):
        from .oss_backup import object_limit
        maximum=object_limit(request.key)
        if expected_bytes is None:
            reserve_bytes=maximum
        else:
            if type(expected_bytes) is not int or not 0<=expected_bytes<=maximum:
                raise ValueError('bounded_original_object_required')
            reserve_bytes=expected_bytes
        identity=self.reserve(request,'get',byte_count=reserve_bytes);self.before_send(identity)
        return self.wrapped.get_object(request)
