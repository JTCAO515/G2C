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
import os
from pathlib import Path
import stat

from .configuration import LIO_SWITCHES,PERF_SWITCHES_API,PERF_SWITCHES_WORKER

PATH=Path('/run/config/switches/switches.env')
STRUCTURAL=frozenset({'CJ_API_PROCESSES','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_LARGE','CJ_BETA_DB_POOL_XLARGE',
                      'CJ_BETA_DB_POOL_SIZE_WORKER','CJ_WORKER_CONCURRENCY_LARGE','CJ_WORKER_SCOPE_CONCURRENCY'})
HOT={'api':(PERF_SWITCHES_API|LIO_SWITCHES)-STRUCTURAL,'worker':(PERF_SWITCHES_WORKER|LIO_SWITCHES)-STRUCTURAL}
KNOWN=HOT['api']|HOT['worker']

_APPLIED={}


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
    import re
    return ' '.join(name+'='+(values[name] if re.fullmatch(r'[0-9A-Za-z_.-]{1,16}',values[name]) else '<set>')
                    for name in sorted(values)) or '-'
