"""Controlled SERVICE-REQUEST@1 concierge fulfillment Unix socket for JT Workbench 2.0 (OW4 #3568).

Completely separate from SIGNIN-ADMIN.1, OPS-METRICS.1, OPS-FEEDBACK.1, and HOT-SWITCH-AGENT.1.
Off by default: CJ_OPS_CONCIERGE_ENABLED empty or absent means no socket and nothing loaded. When set
to 1, serves one private Unix socket at /run/g2c-ops-concierge/concierge.sock for the JT workbench,
which mounts the directory read-only. Directory must be a real directory owned by the serving user,
mode 0750 or 2750; its group is the workbench group (10031), and the socket is chowned to that group
with mode 0660. One process at a time holds concierge.lock (flock, O_NOFOLLOW).

Single-line JSON in, single-line JSON out (protocol OPS-CONCIERGE.1):
  {"version":"OPS-CONCIERGE.1","op":"list","staff":"<username>"}
  {"version":"OPS-CONCIERGE.1","op":"detail","staff":"<username>","request_id":"sr_<hex32>"}
  {"version":"OPS-CONCIERGE.1","op":"advance","staff":"<username>","request_id":"sr_<hex32>",
   "target":"<staff_target>","evidence_body":"<text>","quote":null|{...},"escort":null|{...}}
  {"version":"OPS-CONCIERGE.1","op":"clear_note","staff":"<username>","request_id":"sr_<hex32>"}

Security guarantees:
- Reuses cj_service_request.ops.OpsConsole directly (no parallel state machine or CJ credentials
  exposed to the workbench container).
- Duplicate JSON keys rejected on every request.
- Optional CJ_OPS_CONCIERGE_AUDIT_LOG appends host-side JSONL audit records with O_APPEND|O_NOFOLLOW
  and fsync for bilateral non-repudiation alongside the workbench PostgreSQL audit.
- Any unexpected error on a write operation returns {"outcome":"unknown_outcome"} so operators
  reconcile the original request instead of blindly retrying (matches ops_console_routes.py).
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import signal
from socketserver import StreamRequestHandler, UnixStreamServer
import stat
import threading
import unicodedata

from cj_strict_json import reject_duplicates

ENABLED_ENV = 'CJ_OPS_CONCIERGE_ENABLED'
OPS_URI_ENV = 'CJ_OPS_CONCIERGE_OPS_URI'
RUNTIME_URI_ENV = 'CJ_OPS_CONCIERGE_RUNTIME_URI'
POLICY_FILE_ENV = 'CJ_OPS_CONCIERGE_POLICY_FILE'
AUDIT_LOG_ENV = 'CJ_OPS_CONCIERGE_AUDIT_LOG'
FEATURE_FLAG_ENV = 'CJ_SERVICE_REQUEST_ENABLED'

VERSION = 'OPS-CONCIERGE.1'
SOCKET = Path('/run/g2c-ops-concierge/concierge.sock')
MAX_REQUEST = 24576

STAFF_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}', re.ASCII)
REQUEST_ID_RE = re.compile(r'sr_[0-9a-f]{32}', re.ASCII)
LOCAL_TIME_RE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}', re.ASCII)
STAFF_TARGETS = frozenset({
    'accepted', 'quoted', 'arranged', 'in_progress',
    'completed', 'user_cancelled', 'unavailable', 'outcome_unknown',
})
OPS = {
    'list': {'version', 'op', 'staff'},
    'detail': {'version', 'op', 'staff', 'request_id'},
    'advance': {'version', 'op', 'staff', 'request_id', 'target', 'evidence_body', 'quote', 'escort'},
    'clear_note': {'version', 'op', 'staff', 'request_id'},
}


def enabled(environ=os.environ) -> bool:
    value = environ.get(ENABLED_ENV, '')
    if value not in ('', '1'):
        raise ValueError('explicit ops concierge switch required')
    return value == '1'


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _check_text(value: object, limit: int, *, nonblank: bool = False) -> str:
    if type(value) is not str or '\x00' in value or len(value) > limit:
        raise ValueError('invalid text')
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise ValueError('lone surrogate')
    if nonblank and not ''.join(
        ch for ch in value if unicodedata.category(ch) not in ('Cf', 'Zs', 'Zl', 'Zp', 'Cc')
    ).strip():
        raise ValueError('blank text')
    return value


def _validate_staff(value: object) -> str:
    if type(value) is not str or not STAFF_RE.fullmatch(value):
        raise ValueError('invalid staff')
    return value


def _validate_quote(value: object) -> dict:
    if type(value) is not dict or set(value) != {
        'amount_minor', 'currency', 'payment', 'instructions_en', 'instructions_zh',
    }:
        raise ValueError('invalid quote')
    if type(value['amount_minor']) is not int or not 0 < value['amount_minor'] <= 100_000_000:
        raise ValueError('invalid quote amount')
    if value['currency'] != 'CNY' or value['payment'] != 'outside_app':
        raise ValueError('invalid quote payment')
    return {
        'amount_minor': value['amount_minor'],
        'currency': 'CNY',
        'payment': 'outside_app',
        'instructions_en': _check_text(value['instructions_en'], 500, nonblank=True),
        'instructions_zh': _check_text(value['instructions_zh'], 500, nonblank=True),
    }


def _validate_escort(value: object) -> dict:
    if type(value) is not dict or set(value) != {'escort_display_name', 'arrival'}:
        raise ValueError('invalid escort')
    arrival = value['arrival']
    if type(arrival) is not dict or set(arrival) != {'local_time', 'place'}:
        raise ValueError('invalid arrival')
    if type(arrival['local_time']) is not str or not LOCAL_TIME_RE.fullmatch(arrival['local_time']):
        raise ValueError('invalid arrival time')
    return {
        'escort_display_name': _check_text(value['escort_display_name'], 40, nonblank=True),
        'arrival': {
            'local_time': arrival['local_time'],
            'place': _check_text(arrival['place'], 200, nonblank=True),
        },
    }


def _append_audit_log(audit_path: Path | None, record: dict) -> None:
    if audit_path is None:
        return
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
    fd = os.open(audit_path, flags, 0o600)
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode):
            raise ValueError('audit log must be a regular file')
        line = (json.dumps(record, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')
        with os.fdopen(fd, 'ab') as handle:
            fd = -1
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)


def _staff_ref(staff: str) -> str:
    return f'wb:{staff}'


def _map_exception(exc: Exception, *, write: bool) -> dict:
    name = type(exc).__name__
    if name == 'NotFound':
        return {'outcome': 'not_found'}
    if name == 'FeatureDisabled':
        return {'outcome': 'feature_disabled'}
    if name == 'InvalidTransition':
        return {'outcome': 'conflict'}
    if name == 'InvalidInput':
        code = 'evidence_required' if str(exc) == 'evidence_required' else 'invalid_input'
        return {'outcome': 'invalid', 'detail': code}
    if name == 'CommitUnknown' or write:
        return {'outcome': 'unknown_outcome'}
    return {'outcome': 'unavailable'}


def load_console(environ=os.environ, *, ops_connect=None, runtime_connect=None, policy=None):
    """Return None while CJ_OPS_CONCIERGE_ENABLED is off; otherwise construct OpsConsole or fail closed."""
    if not enabled(environ):
        return None
    from cj_service_request.ops import OpsConsole

    if policy is None:
        policy_path = environ.get(POLICY_FILE_ENV, '')
        if not policy_path:
            raise ValueError('explicit ops concierge policy file required')
        policy = json.loads(
            Path(policy_path).read_text(encoding='utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate policy key'),
        )
    if ops_connect is None or runtime_connect is None:
        import psycopg
        ops_uri = environ.get(OPS_URI_ENV, '')
        rt_uri = environ.get(RUNTIME_URI_ENV, '')
        if not ops_uri or not rt_uri:
            raise ValueError('explicit ops concierge database URIs required')
        ops_connect = lambda: psycopg.connect(ops_uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                              application_name='g2c-ops-concierge-read')
        runtime_connect = lambda: psycopg.connect(rt_uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                                  application_name='g2c-ops-concierge-rt')
    flag = lambda: environ.get(FEATURE_FLAG_ENV) == '1'  # noqa: E731
    return OpsConsole(ops_connect, runtime_connect, policy=policy, flag=flag)


def _audit_path(environ=os.environ) -> Path | None:
    raw = environ.get(AUDIT_LOG_ENV, '')
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        raise ValueError('audit log path must be absolute')
    return path


def answer(console, raw: bytes, *, audit_log: Path | None = None) -> dict:
    """One request line (bytes, newline included) -> fixed answer dict. Never raises."""
    op = None
    staff = None
    request_id = None
    write = False
    try:
        if not raw.endswith(b'\n') or len(raw) > MAX_REQUEST:
            raise ValueError('request too long')
        req = json.loads(
            raw[:-1].decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate concierge field'),
        )
        if (type(req) is not dict or req.get('version') != VERSION
                or type(req.get('op')) is not str or req['op'] not in OPS
                or set(req) != OPS[req['op']]):
            raise ValueError('concierge request shape')
        op = req['op']
        staff = _validate_staff(req['staff'])
        sref = _staff_ref(staff)
        if op == 'list':
            items = console.list_requests(sref)
            return {'outcome': 'ok', 'generated_at': _iso_now(), 'requests': items}
        request_id = req['request_id']
        if type(request_id) is not str or not REQUEST_ID_RE.fullmatch(request_id):
            raise ValueError('invalid request_id')
        if op == 'detail':
            detail = console.detail(sref, request_id)
            return {'outcome': 'ok', 'generated_at': _iso_now(), 'request': detail}
        write = True
        if op == 'clear_note':
            updated = console.clear_note(sref, request_id)
            _append_audit_log(audit_log, {
                'at': _iso_now(), 'staff': staff, 'op': op,
                'request_id': request_id, 'outcome': 'ok',
            })
            return {'outcome': 'ok', 'generated_at': _iso_now(), 'request': updated}
        target = req['target']
        if type(target) is not str or target not in STAFF_TARGETS:
            raise ValueError('invalid target')
        evidence = _check_text(req['evidence_body'], 2000, nonblank=True)
        quote = req['quote']
        escort = req['escort']
        if target == 'quoted':
            quote = _validate_quote(quote)
            if escort is not None:
                raise ValueError('unexpected escort')
        elif target == 'arranged':
            escort = _validate_escort(escort)
            if quote is not None:
                raise ValueError('unexpected quote')
        else:
            if quote is not None or escort is not None:
                raise ValueError('unexpected payload')
        updated = console.advance(sref, request_id, target, evidence, quote=quote, escort=escort)
        _append_audit_log(audit_log, {
            'at': _iso_now(), 'staff': staff, 'op': op,
            'request_id': request_id, 'target': target, 'outcome': 'ok',
        })
        return {'outcome': 'ok', 'generated_at': _iso_now(), 'request': updated}
    except (ValueError, UnicodeError) as exc:
        if type(exc).__name__ in ('InvalidInput', 'InvalidTransition'):
            result = _map_exception(exc, write=write)
            if write:
                try:
                    _append_audit_log(audit_log, {
                        'at': _iso_now(), 'staff': staff, 'op': op,
                        'request_id': request_id, 'outcome': result['outcome'],
                    })
                except OSError:
                    pass
            return result
        return {'outcome': 'invalid', 'detail': 'invalid_input'}
    except Exception as exc:
        result = _map_exception(exc, write=write)
        if write:
            try:
                _append_audit_log(audit_log, {
                    'at': _iso_now(), 'staff': staff, 'op': op,
                    'request_id': request_id, 'outcome': result['outcome'],
                })
            except OSError:
                pass
        return result


def _check_directory(root: Path) -> int:
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) not in (0o750, 0o2750)):
        raise ValueError('owned ops concierge socket directory required')
    return info.st_gid


@contextmanager
def concierge_socket(environ=os.environ, *, path: Path | None = None, console=None, audit_log: Path | None = None):
    console = console if console is not None else load_console(environ)
    if console is None:
        yield
        return
    audit_path = audit_log if audit_log is not None else _audit_path(environ)
    path = Path(path or SOCKET)
    group = _check_directory(path.parent)
    lock = os.open(path.parent / 'concierge.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('ops concierge socket already served') from None
        with _serve(path, group, console, audit_path):
            yield


@contextmanager
def _serve(path: Path, group: int, console, audit_log: Path | None):
    if path.exists() or path.is_symlink():
        meta = path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
            raise ValueError('original ops concierge socket required')
        path.unlink()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(15)
            try:
                result = answer(console, self.rfile.readline(MAX_REQUEST + 1), audit_log=audit_log)
            except OSError:
                return
            try:
                self.wfile.write(json.dumps(result, ensure_ascii=True, separators=(',', ':')).encode('ascii') + b'\n')
            except OSError:
                pass

    with UnixStreamServer(str(path), Handler) as server:
        os.chown(path, -1, group)
        path.chmod(0o660)
        thread = threading.Thread(target=server.serve_forever, name='g2c-ops-concierge', daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Opt-in SERVICE-REQUEST@1 ops concierge Unix socket')
    parser.add_argument('command', choices=('serve',))
    parser.add_argument('--socket', type=Path, default=SOCKET)
    args = parser.parse_args(argv)
    console = load_console()
    if console is None:
        return 0
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _s, _f: stop.set())
    with concierge_socket(path=args.socket, console=console):
        stop.wait()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
