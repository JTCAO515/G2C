"""Hot switches (#2196): change selected switches without rebuilding the api/worker containers.

Off unless CJ_HOT_SWITCHES=1 reaches the container (common.env). Off, nothing here runs: no file is read,
no SIGHUP handler is installed, behaviour is byte-for-byte the previous one.

On, the read-only mount /run/config/switches/switches.env (host: /srv/g2c-beta/switches/switches.env,
root-owned, not group/other-writable) adds NAME=value lines to the environment at start-up, and
`docker kill -s HUP <container>` applies the current file again:
- api (CJ_API_PROCESSES>=2): the parent re-reads the file, then replaces its children one at a time,
  each old one only after its replacement is about to accept; the shared socket is never unserved;
- worker: after the current pass it re-executes itself with its boot environment, so it starts like a
  freshly created container (secrets and this file read again); queued runs wait a few seconds.

Only HOT names are accepted. Structural ones (pool sizes, process count, worker concurrency) still go
through a container rebuild. A name that is also set by common.env or a secret file is refused, so
every switch has exactly one home. A refused file changes nothing: at start-up the container fails as
for any other configuration error, on SIGHUP the running processes keep their switches and alert.
"""
from decimal import Decimal,InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import unicodedata

from cj_api.i18n_locales import SUPPORTED_LOCALES as _SUPPORTED_LOCALES

from .configuration import (
    ACCOUNT_ROSTER_SWITCHES,CALL_LIO_SWITCHES,DASHSCOPE_ROUTING_SWITCHES,LIO_SWITCHES,PERF_SWITCHES_API,PERF_SWITCHES_WORKER,
    PUBLIC_LAUNCH_GUARD_API,PUBLIC_LAUNCH_GUARD_WORKER,
)

PATH=Path('/run/config/switches/switches.env')
STRUCTURAL=frozenset({'CJ_API_PROCESSES','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_LARGE','CJ_BETA_DB_POOL_XLARGE',
                      'CJ_BETA_DB_POOL_SIZE_WORKER','CJ_WORKER_CONCURRENCY_LARGE','CJ_WORKER_SCOPE_CONCURRENCY'})
HOT={
    'api':(PERF_SWITCHES_API|LIO_SWITCHES|ACCOUNT_ROSTER_SWITCHES|PUBLIC_LAUNCH_GUARD_API|CALL_LIO_SWITCHES)-STRUCTURAL,
    'worker':(PERF_SWITCHES_WORKER|LIO_SWITCHES|ACCOUNT_ROSTER_SWITCHES|PUBLIC_LAUNCH_GUARD_WORKER|DASHSCOPE_ROUTING_SWITCHES)-STRUCTURAL,
}
KNOWN=HOT['api']|HOT['worker']

# Aligned with cj_api.i18n_locales.SUPPORTED_LOCALES (8 locales including 'de'; RT-02 / RT-22).
_LOCALES=frozenset(_SUPPORTED_LOCALES)
_DASHSCOPE_REGIONS=frozenset({'cn-beijing','ap-southeast-1'})
_DASHSCOPE_MODELS=frozenset({'qwen3.8-flash','qwen-plus','qwen3.7-plus','qwen4-35b-a3b','qwen4-max'})
_CALL_LIO_REALTIME_MODELS=frozenset({
    'qwen-audio-3.1-realtime-flash',
    'qwen3.8-omni-flash-realtime',
    'qwen-audio-4-live',
})
_DEMO_SUBJECT=re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')


def _zero_one(value):return value in ('0','1')
def _off_on(value):return value in ('off','on')
def _pivot_safety(value):return value in ('off','observe','on')
def _answer_layout(value):return value in ('flat','one-screen')
def _dashscope_region(value):return value in _DASHSCOPE_REGIONS
def _dashscope_model(value):return value in _DASHSCOPE_MODELS
def _call_lio_realtime_model(value):return value in _CALL_LIO_REALTIME_MODELS


def _enabled_locales(value):
    if not value.strip():return False
    tokens=[part.strip() for part in value.split(',')]
    return all(token and token in _LOCALES for token in tokens)


def _int_range(low,high,pattern=r'[0-9]+'):
    def valid(value):
        return re.fullmatch(pattern,value) is not None and low<=int(value)<=high
    return valid


def _float_range(low,high):
    def valid(value):
        if re.fullmatch(r'(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)',value) is None:return False
        parsed=float(value)
        return math.isfinite(parsed) and low<=parsed<=high
    return valid


def _decimal_range(low,high,*,allow_low=True):
    def valid(value):
        if re.fullmatch(r'[0-9]+(?:\.[0-9]{1,6})?',value,re.ASCII) is None:return False
        try:parsed=Decimal(value)
        except InvalidOperation:return False
        if not parsed.is_finite():return False
        return (low<=parsed if allow_low else low<parsed) and parsed<=high
    return valid


def _blocked_subjects_json(value):
    # Pure stdlib mirror of public_launch_guard._parse_blocked_subjects_env so jt/workbench stays decoupled.
    if len(value.encode('utf-8','replace'))>262144:return False
    def reject_dups(pairs):
        keys=[k for k,_ in pairs]
        if len(keys)!=len(set(keys)):raise ValueError('duplicate')
        return dict(pairs)
    try:parsed=json.loads(value,object_pairs_hook=reject_dups)
    except (ValueError,TypeError,RecursionError):return False
    if type(parsed) is not list or len(parsed)>10000:return False
    seen=set()
    for item in parsed:
        if type(item) is not str:return False
        normalized=item.strip()
        if not normalized or len(normalized)>256 or any(unicodedata.category(ch)=='Cc' for ch in normalized):
            return False
        digest=hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]
        if digest in seen:return False
        seen.add(digest)
    return True


def _subject_list(*,allow_all,allow_empty,unique,pattern=None):
    def valid(value):
        if allow_all and value=='all':return True
        try:subjects=json.loads(value)
        except (ValueError,TypeError,RecursionError):return False
        if type(subjects) is not list:return False
        if not allow_empty and not subjects:return False
        if any(type(s) is not str or not s.strip() or (pattern is not None and pattern.fullmatch(s) is None) for s in subjects):
            return False
        if unique and len(set(subjects))!=len(subjects):return False
        return True
    return valid


_ZERO_ONE_KEYS=(
    'CJ_CACHE_MIGRATION_VERSIONS','CJ_EXTERNAL_CACHE','CJ_EXTERNAL_GUARD',
    'CJ_LIO_ALLERGY_NO_GUARANTEE','CJ_LIO_ANSWER_BLOCK_V2','CJ_LIO_CLARIFICATION_LINK','CJ_LIO_CONSULT_CITY',
    'CJ_LIO_DIALOGUE_HISTORY','CJ_LIO_EMPTY_REASK','CJ_LIO_ENTRY_RULES','CJ_LIO_FACT_BLOCKS',
    'CJ_LIO_HARNESS','CJ_LIO_HARNESS_ALLERGY_CARD','CJ_LIO_HARNESS_ALLERGY_OFFER',
    'CJ_LIO_HARNESS_CURRENCY','CJ_LIO_HARNESS_DECISION','CJ_LIO_HARNESS_DECLINE',
    'CJ_LIO_HARNESS_EFFORT','CJ_LIO_HARNESS_F3_TOOLS','CJ_LIO_HARNESS_KB_TOOLS','CJ_LIO_HARNESS_KB_VERIFY','CJ_LIO_HARNESS_LOCAL_HELP_CARD',
    'CJ_LIO_HARNESS_PII_MASK','CJ_LIO_HARNESS_SAFETY_ENFORCE','CJ_LIO_HARNESS_SAFETY_PROFILE',
    'CJ_LIO_HARNESS_SOURCED_ENFORCE','CJ_LIO_HARNESS_TIERED_QWEN','CJ_LIO_HARNESS_TRANSIT_STEPS','CJ_LIO_HARNESS_TRIP_EDIT','CJ_LIO_HARNESS_TRIP_PLAN','CJ_LIO_HARNESS_TRIP_READ','CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK','CJ_LIO_INTAKE_DEDUPE',
    'CJ_LIO_INTAKE_TURNS','CJ_LIO_MEMORY_CONSENT_REQUIRED','CJ_LIO_MEMORY_PREFILTER',
    'CJ_LIO_MUTED_REMINDERS','CJ_LIO_NO_THINK','CJ_LIO_NO_TRAILING_QUESTION','CJ_LIO_PERF_STREAM',
    'CJ_LIO_PLANNING_CONSULT_ANSWER','CJ_LIO_PLAN_DEGRADED_SAVE','CJ_LIO_PLAN_STREAM','CJ_LIO_PROMPT_V2',
    'CJ_LIO_READ_LEASE','CJ_LIO_SAFETY_FIRST','CJ_LIO_SAFETY_LINES','CJ_LIO_SAVE_WORDING',
    'CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_LATER','CJ_LIO_TARGETED_MAX','CJ_LIO_TASKS',
    'CJ_LIO_TIMELINE_STATUS','CJ_LIO_TRIP_LAST_SERVICE','CJ_LIO_TRIP_REMINDERS',
    'CJ_LIO_TRIP_REMINDER_MODEL','CJ_LIO_TRIP_REMINDER_TEXT','CJ_LIO_TRIP_WEATHER_ALERTS',
    'CJ_MESSAGE_DELIVERY_NOTIFY','CJ_WORKER_DB_SESSION_REUSE','CJ_WORKER_DELIVERY_NOTIFY',
    'CJ_WORKER_ISOLATE_SCOPE_FAILURES','CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF',
)
_OFF_ON_KEYS=(
    'CJ_ACCOUNT_ROSTER_ENABLED','CJ_CALL_LIO_ENABLED','CJ_I18N_7LANG','CJ_JOURNEY','CJ_LIO_ANSWER_RICH','CJ_LIO_ARRIVAL_BUTTON','CJ_LIO_CARDS',
    'CJ_LIO_DOMAIN_KB_ENABLED','CJ_LIO_ENTITIES','CJ_LIO_MEMORY_CHAT_ACTIONS','CJ_LIO_MEMORY_COMMANDS',
    'CJ_LIO_MEMORY_FENCE_ONLY','CJ_LIO_MEMORY_GUARD','CJ_LIO_MEMORY_MASK',
    'CJ_LIO_MEMORY_MODEL_V3','CJ_LIO_MEMORY_PROSE','CJ_LIO_MEMORY_SAVE_PROOF',
    'CJ_LIO_MEMORY_STATUS','CJ_LIO_MEMORY_USED','CJ_LIO_OPENING_FILTER','CJ_LIO_PLAN_MEMORY',
    'CJ_LIO_PRACTICAL_STANDALONE','CJ_LLM_COST_BREAKER_FORCE_OPEN','CJ_ME_AVATAR','CJ_ME_PROFILE',
    'CJ_PUBLIC_LAUNCH_GUARD_ENABLED','CJ_V4_TURNS_ENABLED','CJ_VOICE_WALLET_ENABLED',
)
VALUE_VALIDATORS={
    **dict.fromkeys(_ZERO_ONE_KEYS,_zero_one),
    **dict.fromkeys(_OFF_ON_KEYS,_off_on),
    'CJ_CALL_LIO_REALTIME_MODEL':_call_lio_realtime_model,
    'CJ_DASHSCOPE_REGION':_dashscope_region,
    'CJ_DASHSCOPE_MODEL':_dashscope_model,
    'CJ_DASHSCOPE_ANSWER_MODEL':_dashscope_model,
    'CJ_VOICE_DAILY_BUDGET_USD':_decimal_range(Decimal('0'),Decimal('500'),allow_low=True),
    'CJ_I18N_PIVOT_SAFETY':_pivot_safety,
    'CJ_I18N_ENABLED_LOCALES':_enabled_locales,
    'CJ_LIO_ANSWER_LAYOUT':_answer_layout,
    'CJ_API_ADMIT_WAIT_MS':_int_range(0,10000,r'[0-9]{1,5}'),
    'CJ_API_BUSY_RETRY_AFTER':_int_range(1,60,r'[0-9]{1,5}'),
    'CJ_API_MAX_INFLIGHT':_int_range(1,1000,r'[0-9]{1,5}'),
    'CJ_LIO_USER_MAX_PENDING':_int_range(1,20,r'[1-9][0-9]?'),
    'CJ_ME_PROFILE_MIN_AGE':_int_range(13,120,r'[0-9]{2,3}'),
    'CJ_WORKER_IDLE_BACKOFF_SECONDS':_int_range(1,5,r'[1-5]'),
    'CJ_GUARD_AMAP_RATE':_float_range(0.1,1000.0),
    'CJ_GUARD_AMAP_BURST':_int_range(1,1000),
    'CJ_GUARD_AMAP_FAILURES':_int_range(1,100),
    'CJ_GUARD_AMAP_OPEN_SECONDS':_float_range(1.0,600.0),
    'CJ_GUARD_MODEL_RATE':_float_range(0.1,1000.0),
    'CJ_GUARD_MODEL_BURST':_int_range(1,1000),
    'CJ_GUARD_MODEL_FAILURES':_int_range(1,100),
    'CJ_GUARD_MODEL_OPEN_SECONDS':_float_range(1.0,600.0),
    'CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON':_subject_list(allow_all=True,allow_empty=False,unique=True,pattern=_DEMO_SUBJECT),
    'CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON':_subject_list(allow_all=True,allow_empty=True,unique=True),
    'CJ_LIO_HARNESS_SUBJECTS_JSON':_subject_list(allow_all=True,allow_empty=True,unique=True),
    'CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON':_subject_list(allow_all=True,allow_empty=True,unique=True),
    'CJ_LIO_PERF_STREAM_SUBJECTS_JSON':_subject_list(allow_all=False,allow_empty=True,unique=False),
    'CJ_LLM_DAILY_BUDGET_USD':_decimal_range(Decimal('0'),Decimal('100000'),allow_low=True),
    'CJ_LLM_DAILY_BUDGET_WARN_RATIO':_decimal_range(Decimal('0'),Decimal('1'),allow_low=False),
    'CJ_PUBLIC_SIGNUP_IP_HOURLY_LIMIT':_int_range(0,1000,r'[0-9]{1,4}'),
    'CJ_PUBLIC_SIGNUP_IP_DAILY_LIMIT':_int_range(0,10000,r'[0-9]{1,5}'),
    'CJ_PUBLIC_SIGNUP_EMAIL_COOLDOWN_SECONDS':_int_range(0,86400,r'[0-9]{1,5}'),
    'CJ_PUBLIC_SIGNUP_EMAIL_DAILY_LIMIT':_int_range(0,1000,r'[0-9]{1,4}'),
    'CJ_PUBLIC_FREE_DAILY_TURNS_LIMIT':_int_range(0,100000,r'[0-9]{1,6}'),
    'CJ_PUBLIC_FREE_RPM_LIMIT':_int_range(0,10000,r'[0-9]{1,5}'),
    'CJ_PUBLIC_BLOCKED_SUBJECTS_JSON':_blocked_subjects_json,
}

_APPLIED={}


def valid_value(name,value):
    """True when ``value`` matches the consumer contract of registered hot switch ``name``."""
    validator=VALUE_VALIDATORS.get(name)
    return validator is not None and bool(validator(value))


def enabled():
    value=os.environ.get('CJ_HOT_SWITCHES','0')
    if value not in ('0','1'):raise ValueError('explicit_hot_switches_0_or_1_required')
    return value=='1'


def read(role,path=None):
    """The names of this role from the shared file; names only the other role reads are skipped."""
    try:descriptor=os.open(PATH if path is None else path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:return {}
    with os.fdopen(descriptor,'rb') as source:
        metadata=os.fstat(source.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_mode&0o022 or metadata.st_uid not in (0,os.getuid())):
            raise ValueError('root_owned_unshared_switches_file_required')
        raw=source.read(65537)
    if len(raw)>65536:raise ValueError('bounded_switches_file_required')
    parsed={}
    for line in raw.decode('utf8').splitlines():
        if not line.strip() or line.startswith('#'):continue
        name,separator,value=line.partition('=')
        if not separator or name not in KNOWN or name in parsed or not value or '\0' in value or value!=value.strip():
            raise ValueError('explicit_hot_switch_lines_required')
        if not valid_value(name,value):
            raise ValueError('invalid_hot_switch_value:'+name)
        parsed[name]=value
    return {name:value for name,value in parsed.items() if name in HOT[role]}


def check(role,path=None,environ=None):
    """The file's switches for ``role``, refused if any of them is also set by something other than this file."""
    environ=os.environ if environ is None else environ
    values=read(role,path)
    if any(name in environ and environ[name]!=_APPLIED.get(name) for name in values):
        raise ValueError('hot_switch_also_set_outside_switches_file')
    if any(name in environ and environ[name]!=value for name,value in _APPLIED.items()):
        raise ValueError('hot_switch_changed_outside_switches_file')
    return values


def apply(role,path=None,environ=None):
    """Put the file's switches into ``environ``; names this file set before and no longer lists are removed."""
    environ=os.environ if environ is None else environ
    values=check(role,path,environ)
    for name in set(_APPLIED)-set(values):environ.pop(name,None)
    environ.update(values);_APPLIED.clear();_APPLIED.update(values)
    return dict(values)


def summary(values):
    """Log form: short plain values as they are, anything longer (e.g. subject lists) only as set."""
    return ' '.join(name+'='+(values[name] if re.fullmatch(r'[0-9A-Za-z_.-]{1,16}',values[name]) else '<set>')
                    for name in sorted(values)) or '-'
