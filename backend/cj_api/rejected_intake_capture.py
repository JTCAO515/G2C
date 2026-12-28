"""Private rejected intake outputs: actual complete producer + definite Meter ACK.

No request/input copy, paid call, replay, public route or caller-selected path.
The consumer encloses stream+parse and rejects before leaving this lifetime.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime,timezone
from hashlib import sha256
import json,os,re,time,sys,stat,logging,secrets
from pathlib import Path

from cj_usage.authorization_budget import canonical
from cj_strict_json import reject_duplicates
from cj_usage.core import checked_clock_value
from cj_usage.metered_exit import BudgetUnknown
from .runtime_private import private_directory,read_private

SUMMARY_TTL_SECONDS=86400
LEGACY_PLAINTEXT_TTL_SECONDS=7*86400
TTL_SECONDS=SUMMARY_TTL_SECONDS
MAX_OUTPUT_BYTES=48000
MAX_ARTIFACT_BYTES=65536
REGISTRATION='model.lio_intake.9'
OPERATION_KEY='model.lio_intake.0'
SUMMARY_VERSION='G2C-rejected-intake.2'
LEGACY_RAW_VERSION='G2C-rejected-intake.1'
SUMMARY_REDACTION='zero-pii-summary.1'
MODES=('zero_pii_summary','raw_verified')
_SAFE_KEY_RE=re.compile(r'^[A-Za-z0-9_.-]{1,64}$')
_current=ContextVar('rejected_intake_current',default=None)
_sink=ContextVar('rejected_intake_sink',default=None)
_LIFETIME_FACTORY=object()


def build_zero_pii_summary(raw: bytes) -> dict:
    """Extract strictly non-PII structural diagnostic metadata from rejected model bytes.

    Never stores prose, field values, user quotes, emails, phones, or raw UTF-8 strings.
    """
    text = raw.decode('utf-8')
    line_count = text.count('\n') + (1 if text else 0)
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        return dict(json_valid=False, top_level_type='invalid', top_level_keys=[], line_count=line_count)
    if type(parsed) is dict:
        safe_keys = sorted(k for k in parsed.keys() if type(k) is str and _SAFE_KEY_RE.fullmatch(k) is not None)[:32]
        return dict(json_valid=True, top_level_type='object', top_level_keys=safe_keys, line_count=line_count)
    if type(parsed) is list:
        return dict(json_valid=True, top_level_type='array', top_level_keys=[], line_count=line_count)
    return dict(json_valid=True, top_level_type=type(parsed).__name__, top_level_keys=[], line_count=line_count)


class CaptureUnavailable(BudgetUnknown,ValueError):
    """Configuration refuses startup; execution records original UNKNOWN."""
    pass


@dataclass(frozen=True)
class CaptureReceipt:
    status:str
    reference:str|None
    output_sha256:str
    output_bytes:int
    expires_at:str|None


class RejectedIntakeSink:
    def __init__(self,directory,*,clock=time.time,mode='zero_pii_summary'):
        if mode not in MODES:raise CaptureUnavailable('invalid rejected intake sink mode')
        self.directory=Path(directory);self.clock=clock;self.mode=mode;self.next_prune=0
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required')):pass

    def _ttl_for_mode(self):
        return LEGACY_PLAINTEXT_TTL_SECONDS if self.mode=='raw_verified' else SUMMARY_TTL_SECONDS

    def remove(self,reference):
        if re.fullmatch(r'[0-9a-f]{64}',reference)is None:raise CaptureUnavailable('private reference required')
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required'))as fd:
            os.unlink(reference+'.json',dir_fd=fd)

    def _load(self,fd,name):
        try:
            data=json.loads(read_private(name,MAX_ARTIFACT_BYTES,directory_fd=fd),
                object_pairs_hook=reject_duplicates(CaptureUnavailable,'duplicate rejection field'))
            if type(data)is not dict or type(data.get('version'))is not str:
                raise CaptureUnavailable('typed rejection fields required')
            version=data['version']
            if version==SUMMARY_VERSION:
                fields={'version','redaction','reference','registration_id','operation_key','scope_sha256',
                    'message_id','run_id','attempt_id','operation_id','input_sha256','output_sha256',
                    'output_bytes','diagnostic_summary','receipt','code','memory','kernel_sha256',
                    'captured_at','expires_at'}
                strings=fields-{'output_bytes','diagnostic_summary','receipt','memory'}
                if data.keys()!=fields or any(type(data[key])is not str for key in strings):
                    raise CaptureUnavailable('typed rejection fields required')
                if data['redaction']!=SUMMARY_REDACTION or data['reference']+'.json'!=name:
                    raise CaptureUnavailable('original rejection artifact differs')
                if type(data['output_bytes'])is not int or not 0<=data['output_bytes']<=MAX_OUTPUT_BYTES or type(data['receipt'])is not dict:
                    raise CaptureUnavailable('typed rejection count/receipt required')
                summary=data['diagnostic_summary']
                if (type(summary)is not dict or summary.keys()!={'json_valid','top_level_type','top_level_keys','line_count'}
                        or type(summary['json_valid'])is not bool or type(summary['top_level_type'])is not str
                        or type(summary['top_level_keys'])is not list
                        or any(type(k)is not str or _SAFE_KEY_RE.fullmatch(k)is None for k in summary['top_level_keys'])
                        or type(summary['line_count'])is not int or summary['line_count']<0):
                    raise CaptureUnavailable('typed rejection summary required')
                memory=data['memory']
                if memory is not None and(type(memory)is not dict or memory.keys()!={'epoch','payload_sha256'}or
                        type(memory['epoch'])is not int or memory['epoch']<0 or type(memory['payload_sha256'])is not str):
                    raise CaptureUnavailable('typed rejection Memory association required')
                created=datetime.fromisoformat(data['captured_at']);end=datetime.fromisoformat(data['expires_at'])
                if created.tzinfo is None or end.tzinfo is None or not 0<(end-created).total_seconds()<=SUMMARY_TTL_SECONDS:
                    raise CaptureUnavailable('original bounded rejection retention required')
                return data,end.timestamp()
            if version==LEGACY_RAW_VERSION:
                fields={'version','reference','registration_id','operation_key','scope_sha256','message_id','run_id',
                    'attempt_id','operation_id','input_sha256','output_sha256','output_bytes','result_utf8','receipt','code',
                    'memory','kernel_sha256','captured_at','expires_at'}
                strings=fields-{'output_bytes','receipt','memory'}
                if data.keys()!=fields or any(type(data[key])is not str for key in strings):
                    raise CaptureUnavailable('typed rejection fields required')
                if type(data['output_bytes'])is not int or not 0<=data['output_bytes']<=MAX_OUTPUT_BYTES or type(data['receipt'])is not dict:
                    raise CaptureUnavailable('typed rejection count/receipt required')
                memory=data['memory']
                if memory is not None and(type(memory)is not dict or memory.keys()!={'epoch','payload_sha256'}or
                        type(memory['epoch'])is not int or memory['epoch']<0 or type(memory['payload_sha256'])is not str):
                    raise CaptureUnavailable('typed rejection Memory association required')
                if data['reference']+'.json'!=name:
                    raise CaptureUnavailable('original rejection artifact differs')
                raw=data['result_utf8'].encode('utf-8')
                if len(raw)!=data['output_bytes']or sha256(raw).hexdigest()!=data['output_sha256']:
                    raise CaptureUnavailable('original rejection bytes differ')
                created=datetime.fromisoformat(data['captured_at']);end=datetime.fromisoformat(data['expires_at'])
                if created.tzinfo is None or end.tzinfo is None or(end-created).total_seconds()!=LEGACY_PLAINTEXT_TTL_SECONDS:
                    raise CaptureUnavailable('original bounded rejection retention required')
                return data,end.timestamp()
            raise CaptureUnavailable('original rejection artifact differs')
        except (KeyError,TypeError,ValueError,UnicodeError)as error:
            raise CaptureUnavailable('original rejection artifact invalid')from error

    def read(self,reference):
        """Internal storage bytes only; callers must retain original AUTH/source framing."""
        if re.fullmatch(r'[0-9a-f]{64}',reference)is None:raise CaptureUnavailable('private reference required')
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required'))as fd:
            data,expires=self._load(fd,reference+'.json')
        if self.mode=='raw_verified' and data.get('version')!=LEGACY_RAW_VERSION:
            raise CaptureUnavailable('raw verified rejected intake required')
        if self.mode!='raw_verified' and data.get('version')==LEGACY_RAW_VERSION:
            raise CaptureUnavailable('legacy plaintext rejected intake refused')
        if checked_clock_value(self.clock())>=expires:raise CaptureUnavailable('rejected output retention expired')
        return data

    def purge_scope(self,scope_or_sha256: str) -> int:
        """Immediately unlink all rejected-intake files belonging to a scope (for account erasure)."""
        if type(scope_or_sha256)is not str or not scope_or_sha256:
            raise CaptureUnavailable('scope identifier required')
        target_sha = (scope_or_sha256 if re.fullmatch(r'[0-9a-f]{64}', scope_or_sha256)
                      else sha256(scope_or_sha256.encode('utf-8')).hexdigest())
        removed = 0
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required'))as fd:
            for name in os.listdir(fd):
                if re.fullmatch(r'[0-9a-f]{64}\.json', name) is None:
                    continue
                try:
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if not (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()):
                    continue
                try:
                    raw = read_private(name, MAX_ARTIFACT_BYTES, directory_fd=fd)
                    doc = json.loads(raw)
                except (OSError, ValueError, CaptureUnavailable):
                    continue
                if isinstance(doc, dict) and doc.get('scope_sha256') == target_sha:
                    try:
                        os.unlink(name, dir_fd=fd)
                        removed += 1
                    except FileNotFoundError:
                        pass
            os.fsync(fd)
        return removed

    def purge_all(self) -> int:
        """Immediately unlink every owned rejected-intake artifact and partial temp file."""
        removed = 0
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required'))as fd:
            for name in os.listdir(fd):
                try:
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                owned = stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                partial = re.fullmatch(r'\.[0-9a-f]{64}\.[0-9a-f]{32}\.tmp', name) is not None
                final = re.fullmatch(r'[0-9a-f]{64}\.json', name) is not None
                if owned and (partial or final):
                    try:
                        os.unlink(name, dir_fd=fd)
                        removed += 1
                    except FileNotFoundError:
                        pass
            os.fsync(fd)
        return removed

    def prune(self):
        now=checked_clock_value(self.clock())
        if now<self.next_prune:return
        next_prune=now+60
        ttl=self._ttl_for_mode()
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required'))as fd:
            for name in os.listdir(fd):
                try:info=os.stat(name,dir_fd=fd,follow_symlinks=False)
                except FileNotFoundError:continue
                owned=stat.S_ISREG(info.st_mode)and info.st_uid==os.getuid()
                partial=re.fullmatch(r'\.[0-9a-f]{64}\.[0-9a-f]{32}\.tmp',name)is not None
                final=re.fullmatch(r'[0-9a-f]{64}\.json',name)is not None
                if partial and owned:
                    expiry=info.st_mtime+60
                elif final and owned:
                    try:data,expiry=self._load(fd,name)
                    except (OSError,ValueError,CaptureUnavailable):
                        logging.getLogger('cj_usage.audit').warning('REJECTED_INTAKE_ARTIFACT_INVALID name_sha256=%s',sha256(name.encode()).hexdigest())
                        expiry=info.st_mtime+ttl
                    else:
                        if self.mode!='raw_verified' and data.get('version')==LEGACY_RAW_VERSION:
                            # #A01 P1-12(c): immediately purge legacy 7-day plaintext files on prune.
                            logging.getLogger('cj_usage.audit').warning(
                                'REJECTED_INTAKE_LEGACY_PLAINTEXT_PURGED name_sha256=%s',
                                sha256(name.encode()).hexdigest(),
                            )
                            expiry=now
                else:
                    logging.getLogger('cj_usage.audit').warning('REJECTED_INTAKE_UNKNOWN_ENTRY name_sha256=%s',sha256(name.encode()).hexdigest())
                    continue
                if now>=expiry:
                    try:os.unlink(name,dir_fd=fd)
                    except FileNotFoundError:pass
                else:next_prune=min(next_prune,expiry)
        self.next_prune=next_prune

    def persist(self,operation,raw,metadata,memory,code,check):
        self.prune();now=checked_clock_value(self.clock())
        ttl=self._ttl_for_mode()
        expires=datetime.fromtimestamp(now+ttl,timezone.utc).isoformat()
        ref=sha256(canonical([operation.binding.scope,operation.binding.run_id,
            operation.operation_key,operation.command.attempt_id])).hexdigest()
        if self.mode=='raw_verified':
            value=dict(version=LEGACY_RAW_VERSION,reference=ref,registration_id=REGISTRATION,
                operation_key=OPERATION_KEY,scope_sha256=sha256(operation.binding.scope.encode()).hexdigest(),
                message_id=operation.binding.message_id,run_id=operation.binding.run_id,
                attempt_id=operation.command.attempt_id,operation_id=operation.command.operation_id,
                input_sha256=operation.command.input_digest,output_sha256=sha256(raw).hexdigest(),
                output_bytes=len(raw),result_utf8=raw.decode('utf-8'),receipt=dict(metadata),code=code,
                memory=memory,kernel_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                captured_at=datetime.fromtimestamp(now,timezone.utc).isoformat(),expires_at=expires)
        else:
            value=dict(version=SUMMARY_VERSION,redaction=SUMMARY_REDACTION,reference=ref,registration_id=REGISTRATION,
                operation_key=OPERATION_KEY,scope_sha256=sha256(operation.binding.scope.encode()).hexdigest(),
                message_id=operation.binding.message_id,run_id=operation.binding.run_id,
                attempt_id=operation.command.attempt_id,operation_id=operation.command.operation_id,
                input_sha256=operation.command.input_digest,output_sha256=sha256(raw).hexdigest(),
                output_bytes=len(raw),diagnostic_summary=build_zero_pii_summary(raw),receipt=dict(metadata),code=code,
                memory=memory,kernel_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                captured_at=datetime.fromtimestamp(now,timezone.utc).isoformat(),expires_at=expires)
        encoded=canonical(value)
        if len(encoded)>MAX_ARTIFACT_BYTES:raise CaptureUnavailable('rejection artifact bound exceeded')
        with private_directory(self.directory,CaptureUnavailable('private rejection directory required'))as fd:
            check()
            temporary='.'+ref+'.'+secrets.token_hex(16)+'.tmp'
            published=False
            out=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
            try:
                with os.fdopen(out,'wb')as target:
                    target.write(encoded);target.flush();os.fsync(target.fileno())
                    check()
                check()
                os.link(temporary,ref+'.json',src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
                published=True
                os.fsync(fd);check()
            except BaseException:
                if published:os.unlink(ref+'.json',dir_fd=fd)
                raise
            finally:
                try:os.unlink(temporary,dir_fd=fd)
                except FileNotFoundError:pass
        return CaptureReceipt('CAPTURED',ref,value['output_sha256'],len(raw),expires)


class OriginalIntakeReadLifetime:
    """Opaque original producer lifetime, never reconstructed from persisted refs."""
    def __init__(self,capture,*,_factory):
        if _factory is not _LIFETIME_FACTORY:raise CaptureUnavailable('actual producer lifetime required')
        self.capture=capture

    @contextmanager
    def hold(self,context,binding,operation_id,input_sha256,descriptor):
        capture=self.capture
        if not capture.active or capture.observed is None or capture.settled is None:
            raise CaptureUnavailable('original producer lifetime ended')
        operation,_,_,lifetime,original_descriptor=capture.observed
        if (context.scope!=binding.scope or operation.binding!=binding
                or operation.command.operation_id!=operation_id
                or operation.command.input_digest!=input_sha256 or original_descriptor!=descriptor):
            raise CaptureUnavailable('original producer association changed')
        context.principal
        capture.check_running()
        with lifetime()as check:
            check();yield check;check()


class IntakeCapture:
    def __init__(self,binding,check_running):
        self.binding,self.check_running=binding,check_running
        self.sink=_sink.get();self.active=True;self.observed=None;self.settled=None;self.result=None

    def observe(self,operation,raw,metadata,lifetime,memory=None):
        if not self.active:raise CaptureUnavailable('intake capture lifetime ended')
        if self.sink is None:return
        if (operation.binding!=self.binding or operation.registration_id!=REGISTRATION
                or operation.operation_key!=OPERATION_KEY or operation.command.kind!='model'):
            raise CaptureUnavailable('original intake binding changed')
        if self.observed is not None:raise CaptureUnavailable('original intake already observed')
        if len(raw)>MAX_OUTPUT_BYTES:raise CaptureUnavailable('rejected output bound exceeded')
        raw.decode('utf-8')
        receipt={key:metadata[key]for key in ('receipt_sha256','model_id','endpoint','region','usage','response_id')if key in metadata}
        self.observed=(operation,raw,receipt,lifetime,memory)

    def acknowledge(self,operation,attempt):
        if self.observed is None:return
        original,raw,metadata,_,_=self.observed
        if (operation!=original or attempt.command!=original.command or attempt.state!='settled'
                or attempt.cancelled or attempt.exceeded or attempt.receipt is None
                or attempt.receipt.receipt_id!='live:'+metadata['receipt_sha256']
                or attempt.receipt.actual!=1 or attempt.receipt.output!=len(raw.decode('utf-8'))):
            raise CaptureUnavailable('definite original intake settlement required')
        self.settled=attempt

    def reject(self,code,output_utf8):
        digest=sha256(output_utf8).hexdigest()
        if not self.active:raise CaptureUnavailable('intake capture lifetime ended')
        if re.fullmatch(r'[a-z][a-z0-9_.:-]{0,95}',code)is None:raise CaptureUnavailable('diagnostic code required')
        if self.observed is None or self.settled is None:
            return CaptureReceipt('NOT_CAPTURED',None,digest,len(output_utf8),None)
        operation,raw,metadata,lifetime,memory=self.observed
        if raw!=output_utf8:raise CaptureUnavailable('rejected bytes differ from actual producer')
        created=None
        try:
            with lifetime()as source_check:
                def check():
                    self.check_running();source_check()
                check()
                if self.result is not None:return self.result
                created=self.sink.persist(operation,raw,metadata,memory,code,check)
            self.result=created
            return self.result
        except BaseException:
            if created is not None:self.sink.remove(created.reference)
            raise

    def read_lifetime(self):
        if not self.active or self.observed is None or self.settled is None:
            raise CaptureUnavailable('actual complete producer lifetime required')
        return OriginalIntakeReadLifetime(self,_factory=_LIFETIME_FACTORY)

    def close(self):
        self.active=False;self.observed=None;self.settled=None


@contextmanager
def use_rejected_intake_sink(sink):
    token=_sink.set(sink)
    try:yield
    finally:_sink.reset(token)


@contextmanager
def capture_rejected_intake(binding,*,check_running):
    if _current.get()is not None:raise CaptureUnavailable('nested intake capture prohibited')
    capture=IntakeCapture(binding,check_running);token=_current.set(capture)
    try:yield capture
    finally:capture.close();_current.reset(token)


def observe_complete(operation,raw,metadata,lifetime):
    capture=_current.get()
    if capture is not None:capture.observe(operation,raw,metadata,lifetime)


def acknowledge_settlement(operation,attempt):
    capture=_current.get()
    if capture is not None:capture.acknowledge(operation,attempt)


def intake_memory_descriptor(memory,messages):
    """The memory association of a rejected intake.9 call: the run's epoch and the hash of the memory packet the model
    was actually given. With the guard off the expected bytes come from the authorized snapshot,
    not from a caller's message. The original epoch and read lifetime are still required."""
    if memory is None:return None
    from cj_message import lio_plan_memory
    if lio_plan_memory.guard_enabled():
        payload=lio_plan_memory.given_payload(messages)
        if payload is None:return None
    else:
        payload=memory.payload
        from .lio_harness.switch import pii_mask_enabled
        if pii_mask_enabled():
            from .real_services import mask_model_text
            payload=mask_model_text(payload.decode('utf-8')).encode('utf-8')
    return dict(epoch=memory.snapshot.epoch,payload_sha256=sha256(payload).hexdigest())


def observe_stream(operation,stream,metadata,lifetime,memory=None):
    capture=_current.get()
    if capture is None or capture.sink is None:
        yield from stream
        return
    chunks=[]
    try:
        for part in stream:
            if type(part) is str:chunks.append(part)
            yield part
        with lifetime()as check:
            check();capture.observe(operation,''.join(chunks).encode('utf-8'),metadata,lifetime,memory);check()
    finally:
        primary=sys.exception()
        try:stream.close()
        except Exception:
            if primary is not None:primary.add_note('original intake stream cleanup failed')
            else:raise CaptureUnavailable('original intake stream cleanup unavailable')from None


def main():
    import argparse
    parser=argparse.ArgumentParser(description='Prune/purge private rejected outputs; no provider/database access.')
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--prune',type=Path)
    group.add_argument('--purge-all',type=Path)
    group.add_argument('--purge-scope',nargs=2,metavar=('DIR','SCOPE_OR_SHA256'))
    args=parser.parse_args()
    if args.prune is not None:
        RejectedIntakeSink(args.prune).prune()
        print('REJECTED_INTAKE_PRUNE_COMPLETE')
    elif args.purge_all is not None:
        removed=RejectedIntakeSink(args.purge_all).purge_all()
        print(f'REJECTED_INTAKE_PURGE_ALL_COMPLETE removed={removed}')
    else:
        directory,scope=args.purge_scope
        removed=RejectedIntakeSink(Path(directory)).purge_scope(scope)
        print(f'REJECTED_INTAKE_PURGE_SCOPE_COMPLETE removed={removed}')


if __name__=='__main__':main()
