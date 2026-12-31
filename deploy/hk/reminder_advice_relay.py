"""Private worker relay for the model-written closing advice of trip reminder cards (A-7 #2851), closed by default.

The api answers GET /v1/trip-reminders and asks this socket, with a short timeout, for the advice already written for
its cards; the worker owns the DashScope key (`CJ_MODEL_API_KEY`), the HK cash journal and the cache
(cj_api.lio_reminder_text). Nothing here waits for a model. Both sides act only with `CJ_LIO_TRIP_REMINDER_MODEL=1`;
a worker whose switches change re-executes, so the worker reads it once at startup.
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import socket
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer
import stat
import sys
from threading import BoundedSemaphore, Thread

from cj_strict_json import reject_duplicates


SOCKET = Path('/run/g2c-demo/reminder-advice.sock')
MAX_ITEMS = 40
MAX_BODY = 256 * 1024
MAX_RESPONSE = 64 * 1024
CLIENT_TIMEOUT = 0.3   # seconds, for each of connect, send and read on the local socket


def lookup(items, *, path=SOCKET, enqueue=False):
    """One advice (str) or None per `(record, language, name)`. Any failure to ask is all None: the template."""
    nothing = [None] * len(items)
    if not items or len(items) > MAX_ITEMS:
        return nothing
    try:
        cards = [[record, language, None] for record, language, _ in items]
        payload = {'enqueue': cards} if enqueue else cards
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()
        if len(raw) > MAX_BODY:
            return nothing
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(CLIENT_TIMEOUT)
            connection.connect(str(path))
            connection.sendall(len(raw).to_bytes(4, 'big') + raw)
            with connection.makefile('rb') as incoming:
                size = int.from_bytes(incoming.read(4), 'big')
                if not 0 < size <= MAX_RESPONSE:
                    return nothing
                raw = incoming.read(size)
                if len(raw) != size:
                    return nothing
                reply = json.loads(raw)
    except (OSError, ValueError, TypeError, RecursionError):
        return nothing
    if type(reply) is not list or len(reply) != len(items) or any(a is not None and type(a) is not str for a in reply):
        return nothing
    return reply


def register_reminder_advice(app, *, source=lookup):
    app.state.reminder_advice = source
    app.state.reminder_advice_enqueue = lambda items: source(items, enqueue=True)


def answer(incoming, service):
    """The reply bytes for one request stream, or None for a request that is not the agreed shape."""
    size = int.from_bytes(incoming.read(4), 'big')
    if not 0 < size <= MAX_BODY:
        return None
    raw = incoming.read(size)
    if len(raw) != size:
        return None
    try:
        value = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate reminder field'))
    except (ValueError, RecursionError):
        return None
    enqueue = type(value) is dict and set(value) == {'enqueue'}
    if enqueue:
        value = value['enqueue']
    if type(value) is not list or not 0 < len(value) <= MAX_ITEMS:
        return None
    for item in value:
        if (type(item) is not list or len(item) != 3 or type(item[0]) is not dict or type(item[1]) is not str
                or not (item[2] is None or type(item[2]) is str)):
            return None
    items = [tuple(item) for item in value]
    if enqueue:
        service.enqueue(items)
        return json.dumps([None] * len(items)).encode()
    encoded = json.dumps(service.lookup(items), ensure_ascii=False,
                         separators=(',', ':')).encode()
    return encoded if len(encoded) <= MAX_RESPONSE else None


@contextmanager
def advice_socket(service, *, path=SOCKET):
    root = path.parent.lstat()
    if not stat.S_ISDIR(root.st_mode) or root.st_uid != os.getuid() or stat.S_IMODE(root.st_mode) != 0o700:
        raise ValueError('owned private reminder socket directory required')
    slots = BoundedSemaphore(4)

    class Handler(StreamRequestHandler):
        def handle(self):
            self.request.settimeout(2)
            if not slots.acquire(blocking=False):
                return
            try:
                encoded = answer(self.rfile, service)
                if encoded is not None:
                    self.wfile.write(len(encoded).to_bytes(4, 'big') + encoded)
            except Exception:  # no answer is the template on the api's side; nothing from the request is printed
                pass
            finally:
                slots.release()

    class Server(ThreadingUnixStreamServer):
        daemon_threads = True

    lock = os.open(path.with_suffix('.lock'), os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as control:
        fcntl.flock(control, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.exists() or path.is_symlink():
            info = path.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise ValueError('invalid previous reminder socket')
            path.unlink()
        with Server(str(path), Handler) as server:
            path.chmod(0o600)
            thread = Thread(target=server.serve_forever, daemon=True, name='reminder-advice-relay')
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()
                path.unlink()


def build(authorization_guard):
    """The worker's service from its environment and the original HK journal."""
    from cj_api.lio_reminder_text import AdviceCache, DashScopeAdvice, ReminderAdvice
    from cj_trip.local_reminder_read import known_names
    from cj_usage.authorization_budget import AuthorizationBudget, HK_JOURNAL_ROOT
    from cj_usage.reminder_budget import ReminderBudget, resolve_region
    region = resolve_region()
    model = DashScopeAdvice(os.environ['CJ_MODEL_API_KEY'], region=region)
    journal = AuthorizationBudget(HK_JOURNAL_ROOT, authorization_guard=authorization_guard, demo=True)
    known_names()  # a place list that does not load keeps the whole feature off, before anything is paid for
    return ReminderAdvice(AdviceCache(HK_JOURNAL_ROOT / 'reminder-advice.sqlite'), model,
                          ReminderBudget(journal, region=region), known_names)


@contextmanager
def active_reminder_advice(authorization_guard, *, environ=None, factory=build, serve=advice_socket):
    from cj_trip.local_reminder_read import model_enabled
    if not model_enabled(environ):
        yield
        return
    service = running = None
    try:
        service = factory(authorization_guard)
        running = serve(service)
        running.__enter__()
    except Exception as error:  # a reminder card without model words is the designed fallback; the worker must start
        service = running = None
        print('ALERT reminder_advice_unavailable error_type=' + type(error).__name__, file=sys.stderr, flush=True)
    if service is None:
        yield
        return
    service.start()
    try:
        yield
    finally:
        service.stop()
        running.__exit__(None, None, None)
