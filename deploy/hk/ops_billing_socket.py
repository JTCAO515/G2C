"""Read-only Apple IAP subscription & order lookup Unix socket for JT Workbench 2.0 (OW4 #3568).

Off by default: CJ_OPS_BILLING_ENABLED empty or absent means no socket and nothing loaded. When set
to 1, serves one private Unix socket at /run/g2c-ops-billing/billing.sock for the JT workbench, which
mounts the directory read-only. Directory must be a real directory owned by the serving user, mode
0750 or 2750; its group is the workbench group (10031), and the socket is chowned to that group with
mode 0660. One process at a time holds billing.lock (flock, O_NOFOLLOW).

Single-line JSON in, single-line JSON out (protocol OPS-BILLING.1):
  {"version":"OPS-BILLING.1","op":"lookup","staff":"<username>","account_id":"<id12>"|null,"original_transaction_id":"<tx>"|null}

Exactly one of `account_id` or `original_transaction_id` must be provided. Read-only transactions only;
if Apple IAP storage (`public.cj_iap_entitlement`) is not yet deployed, honestly returns
{"outcome":"ok","source_ready":false,"entitlement":null,"generated_at":"..."} with zero fake data.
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

from cj_strict_json import reject_duplicates

ENABLED_ENV = 'CJ_OPS_BILLING_ENABLED'
DATABASE_ENV = 'CJ_OPS_BILLING_URI'

VERSION = 'OPS-BILLING.1'
SOCKET = Path('/run/g2c-ops-billing/billing.sock')
MAX_REQUEST = 1024

STAFF_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}', re.ASCII)
ACCOUNT_ID_RE = re.compile(r'[a-z0-9]{12}', re.ASCII)
TX_ID_RE = re.compile(r'[A-Za-z0-9_-]{6,32}', re.ASCII)
OPS = {
    'lookup': {'version', 'op', 'staff', 'account_id', 'original_transaction_id'},
}
TIMEOUTS = ("SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '5s'")


def enabled(environ=os.environ) -> bool:
    value = environ.get(ENABLED_ENV, '')
    if value not in ('', '1'):
        raise ValueError('explicit ops billing switch required')
    return value == '1'


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _mask_tx(tx_id: str | None) -> str | None:
    if not tx_id:
        return None
    tail = tx_id[-4:] if len(tx_id) >= 4 else tx_id
    return f'****{tail}'


class Unavailable(Exception):
    """Billing source refused or failed; answer nothing sensitive."""


class OpsBillingReader:
    def __init__(self, connect):
        if not callable(connect):
            raise ValueError('connect callable required')
        self._connect = connect

    def lookup(self, staff: str, *, account_id: str | None, original_transaction_id: str | None) -> dict:
        if type(staff) is not str or not STAFF_RE.fullmatch(staff):
            raise ValueError('invalid staff')
        if (account_id is None) == (original_transaction_id is None):
            raise ValueError('exactly one lookup key required')
        if account_id is not None and (type(account_id) is not str or not ACCOUNT_ID_RE.fullmatch(account_id)):
            raise ValueError('invalid account_id')
        if original_transaction_id is not None and (
            type(original_transaction_id) is not str or not TX_ID_RE.fullmatch(original_transaction_id)
        ):
            raise ValueError('invalid original_transaction_id')
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                    for stmt in TIMEOUTS:
                        cur.execute(stmt)
                    row = cur.execute(
                        "SELECT to_regclass('public.cj_iap_entitlement') IS NOT NULL",
                    ).fetchone()
                    now = datetime.now(timezone.utc)
                    if not (row and row[0]):
                        return {
                            'outcome': 'ok',
                            'source_ready': False,
                            'generated_at': _iso_utc(now),
                            'entitlement': None,
                        }
                    if account_id is not None:
                        found = cur.execute(
                            'SELECT account_id, original_transaction_id, product_tier, state, '
                            'expires_at, environment, auto_renew, updated_at '
                            'FROM public.cj_iap_entitlement WHERE account_id = %s LIMIT 1',
                            (account_id,),
                        ).fetchone()
                    else:
                        found = cur.execute(
                            'SELECT account_id, original_transaction_id, product_tier, state, '
                            'expires_at, environment, auto_renew, updated_at '
                            'FROM public.cj_iap_entitlement WHERE original_transaction_id = %s LIMIT 1',
                            (original_transaction_id,),
                        ).fetchone()
                    if found is None:
                        return {
                            'outcome': 'ok',
                            'source_ready': True,
                            'generated_at': _iso_utc(now),
                            'entitlement': None,
                        }
                    acc, tx_id, tier, state, expires_at, env_name, auto_renew, updated_at = found
                    return {
                        'outcome': 'ok',
                        'source_ready': True,
                        'generated_at': _iso_utc(now),
                        'entitlement': {
                            'account_id': str(acc),
                            'order_ref_mask': _mask_tx(str(tx_id) if tx_id is not None else None),
                            'product_tier': str(tier),
                            'state': str(state),
                            'expires_at': _iso_utc(expires_at) if isinstance(expires_at, datetime) else expires_at,
                            'environment': str(env_name),
                            'auto_renew': bool(auto_renew),
                            'updated_at': _iso_utc(updated_at) if isinstance(updated_at, datetime) else updated_at,
                        },
                    }
        except ValueError:
            raise
        except Exception:
            raise Unavailable() from None


def load_reader(environ=os.environ, *, connect=None) -> OpsBillingReader | None:
    if not enabled(environ):
        return None
    if connect is None:
        import psycopg
        uri = environ.get(DATABASE_ENV, '')
        if not uri:
            raise ValueError('explicit ops billing database required')
        connect = lambda: psycopg.connect(uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                          application_name='g2c-ops-billing')
    return OpsBillingReader(connect)


def answer(reader: OpsBillingReader, raw: bytes) -> dict:
    try:
        if not raw.endswith(b'\n') or len(raw) > MAX_REQUEST:
            raise ValueError('request too long')
        req = json.loads(
            raw[:-1].decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate billing field'),
        )
        if (type(req) is not dict or req.get('version') != VERSION
                or type(req.get('op')) is not str or req['op'] not in OPS
                or set(req) != OPS[req['op']]):
            raise ValueError('billing request shape')
        return reader.lookup(
            req['staff'],
            account_id=req['account_id'],
            original_transaction_id=req['original_transaction_id'],
        )
    except (ValueError, UnicodeError):
        return {'outcome': 'invalid'}
    except Unavailable:
        return {'outcome': 'unavailable'}
    except Exception:
        return {'outcome': 'unavailable'}


def _check_directory(root: Path) -> int:
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) not in (0o750, 0o2750)):
        raise ValueError('owned ops billing socket directory required')
    return info.st_gid


@contextmanager
def billing_socket(environ=os.environ, *, path: Path | None = None, reader: OpsBillingReader | None = None):
    reader = reader if reader is not None else load_reader(environ)
    if reader is None:
        yield
        return
    path = Path(path or SOCKET)
    group = _check_directory(path.parent)
    lock = os.open(path.parent / 'billing.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('ops billing socket already served') from None
        with _serve(path, group, reader):
            yield


@contextmanager
def _serve(path: Path, group: int, reader: OpsBillingReader):
    if path.exists() or path.is_symlink():
        meta = path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
            raise ValueError('original ops billing socket required')
        path.unlink()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            try:
                result = answer(reader, self.rfile.readline(MAX_REQUEST + 1))
            except OSError:
                return
            try:
                self.wfile.write(json.dumps(result, ensure_ascii=True, separators=(',', ':')).encode('ascii') + b'\n')
            except OSError:
                pass

    with UnixStreamServer(str(path), Handler) as server:
        os.chown(path, -1, group)
        path.chmod(0o660)
        thread = threading.Thread(target=server.serve_forever, name='g2c-ops-billing', daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Opt-in read-only Apple IAP ops billing Unix socket')
    parser.add_argument('command', choices=('serve',))
    parser.add_argument('--socket', type=Path, default=SOCKET)
    args = parser.parse_args(argv)
    reader = load_reader()
    if reader is None:
        return 0
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _s, _f: stop.set())
    with billing_socket(path=args.socket, reader=reader):
        stop.wait()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
