"""Staff admin socket of the Demo signing worker (#1883 user admin P1, coord/design-signin-A/USER-ADMIN-SCOPE.md).

Off by default: CJ_SIGNIN_ADMIN_ENABLED empty or absent means no socket and nothing loaded. When set to 1 the worker
serves one private Unix socket at /run/g2c-signin-admin/admin.sock for the JT workbench (P2), which mounts the
directory read-only. The directory must be a real directory owned by the worker's user, mode 0750; its group is the
workbench's group, set by the host (Hong Kong runbook). The socket is 0660.

One JSON line in, one JSON line out, one call at a time:
  {"version":"SIGNIN-ADMIN.1","op":"accounts","staff":"<workbench username>"}
  {"version":"SIGNIN-ADMIN.1","op":"lookup","staff":"<workbench username>","email":"<address>"}
Answers: {"outcome":"ok","accounts":[...]} | {"outcome":"ok","account":"<12>"|null} | {"outcome":"invalid"} |
{"outcome":"unavailable"}. Nothing is logged: neither the address nor any answer.

The database connection is the cj_signin_admin role (migration 0066) from CJ_SIGNIN_ADMIN_URI; its credential is
JT's step and is never generated or printed here. The identity key is the signing worker's own.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from socketserver import StreamRequestHandler, UnixStreamServer
import stat
import threading

from cj_strict_json import reject_duplicates

ENABLED_ENV = 'CJ_SIGNIN_ADMIN_ENABLED'
DATABASE_ENV = 'CJ_SIGNIN_ADMIN_URI'
VERSION = 'SIGNIN-ADMIN.1'
SOCKET = Path('/run/g2c-signin-admin/admin.sock')
MAX_REQUEST = 1024
OPS = {'accounts': {'version', 'op', 'staff'}, 'lookup': {'version', 'op', 'staff', 'email'}}


def enabled(environ=os.environ):
    value = environ.get(ENABLED_ENV, '')
    if value not in ('', '1'):
        raise ValueError('explicit signin admin switch required')
    return value == '1'


def load_admin(environ=os.environ, *, connect=None):
    """None while the switch is off; otherwise the configured SigninAdmin, or ValueError."""
    if not enabled(environ):
        return None
    from cj_auth.signin_admin import SigninAdmin
    from .formal_signin import IDENTITY_KEY_ENV, _key
    if connect is None:
        import psycopg
        uri = environ.get(DATABASE_ENV, '')
        if not uri:
            raise ValueError('explicit signin admin database required')
        connect = lambda: psycopg.connect(uri, autocommit=False, connect_timeout=3,  # noqa: E731
                                          application_name='g2c-signin-admin')
    return SigninAdmin(_key(environ, IDENTITY_KEY_ENV), connect)


def answer(admin, raw):
    """One request line (bytes, newline included) -> the answer dict. Never raises."""
    from cj_auth.signin_admin import Unavailable
    try:
        if not raw.endswith(b'\n') or len(raw) > MAX_REQUEST:
            raise ValueError('request too long')
        request = json.loads(raw[:-1].decode('utf-8'),
                             object_pairs_hook=reject_duplicates(ValueError, 'duplicate admin field'))
        if (type(request) is not dict or request.get('version') != VERSION or request.get('op') not in OPS
                or set(request) != OPS[request['op']]):
            raise ValueError('admin request shape')
        if request['op'] == 'accounts':
            return dict(outcome='ok', accounts=admin.accounts(request['staff']))
        return dict(outcome='ok', account=admin.lookup(request['staff'], request['email']))
    except (ValueError, UnicodeError):
        return dict(outcome='invalid')
    except Unavailable:
        return dict(outcome='unavailable')


def _check_directory(root):
    info = root.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o750):
        raise ValueError('owned signin admin socket directory required')


@contextmanager
def admin_socket(environ=os.environ, *, path=None, admin=None):
    admin = admin if admin is not None else load_admin(environ)
    if admin is None:
        yield
        return
    path = Path(path or SOCKET)
    _check_directory(path.parent)
    if path.exists() or path.is_symlink():
        meta = path.lstat()
        if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
            raise ValueError('original signin admin socket required')
        path.unlink()

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            try:
                result = answer(admin, self.rfile.readline(MAX_REQUEST + 1))
            except OSError:
                return
            try:
                self.wfile.write(json.dumps(result, separators=(',', ':')).encode('ascii') + b'\n')
            except OSError:
                pass

    with UnixStreamServer(str(path), Handler) as server:  # serves one call at a time
        path.chmod(0o660)
        thread = threading.Thread(target=server.serve_forever, name='g2c-signin-admin', daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink()
