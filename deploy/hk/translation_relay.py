"""A content-free HTTP relay into the existing HK worker's private socket."""

from base64 import b64decode
from contextlib import contextmanager, ExitStack
import fcntl
import json
import os
from pathlib import Path
import re
import socket
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer
import sqlite3
import stat
import struct
import sys
from threading import BoundedSemaphore, Thread

from fastapi import Request
from fastapi.responses import JSONResponse, Response
import psycopg
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from cj_api.composition import CompositionUnavailable
from cj_api.local_account_admission_v2 import account_checker_for
from cj_api.local_app import scope_for
from cj_api.translation import (
    DashScopeTranslation, IMAGE_LAYOUT_ROUTE, IMAGE_LAYOUT_VERSION, MAX_BODY, MAX_TTS_STAMPED_WAV,
    MAX_TTS_WAV, ROUTE, TTS_ROUTE, TTS_VERSION,
    TranslationError, TranslationInput, TranslationRelay, TtsInput, VERSION,
)
from cj_usage.authorization_budget import AuthorizationBudget, HK_JOURNAL_ROOT
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.translation_budget import TranslationBudget, TranslationDuplicate, TranslationLimit

from .configuration import (
    TRANSLATION_IMAGE_LAYOUT_ENABLED, TRANSLATION_INTERNAL_SUBJECTS, TRANSLATION_TTS_ENABLED,
)
from .plugin_roster import configured_translation_subjects, formal_pool



SOCKET = Path('/run/g2c-demo/translation.sock')
STATE_VERSION = 'TRANSLATION-state.1'
TOKEN_LIMIT = 4096
MAX_RESPONSE = 256 * 1024
MAX_TTS_RESPONSE = 4 * ((MAX_TTS_STAMPED_WAV + 2) // 3) + 256
REQUEST_TIMEOUT = 50
MAX_CONCURRENT = 4


def _error(code):
    return dict(version=VERSION, error=code)


def _token_valid(value):
    return 0 < len(value) <= TOKEN_LIMIT and all(0x21 <= c <= 0x7e for c in value)


def _response(channel, limit=MAX_RESPONSE):
    size = int.from_bytes(channel.read(4), 'big')
    if not 0 < size <= limit:
        raise ValueError('bounded translation response required')
    raw = channel.read(size)
    if len(raw) != size:
        raise ValueError('partial translation response')
    status, body = json.loads(raw)
    if status not in (200, 400, 401, 403, 409, 413, 422, 429, 502, 503) or type(body) is not dict:
        raise ValueError('invalid translation response')
    return status, body


def socket_request(token, raw, *, path=SOCKET, tts=False, layout=False, timeout=REQUEST_TIMEOUT):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        connection.connect(str(path))
        operation = b'\x03' if layout else b'\x01'
        if tts:
            operation = b'\x02'
        connection.sendall(operation + token.encode('ascii') + b'\n' + len(raw).to_bytes(4, 'big') + raw)
        with connection.makefile('rb') as incoming:
            return _response(incoming, MAX_TTS_RESPONSE if tts else MAX_RESPONSE)


def translation_state(path=SOCKET, *, worker_pid=1):
    """Read enablement from PID 1 of the exact running worker container."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(3)
        connection.connect(str(path))
        pid, uid, _ = struct.unpack('3i', connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
        if pid != worker_pid or uid != os.getuid():
            raise ValueError('translation state is not from the active worker')
        connection.sendall(b'\x00')
        with connection.makefile('rb') as incoming:
            status, body = _response(incoming)
    if (status != 200 or set(body) != {'version', 'enabled'} or body['version'] != STATE_VERSION
            or type(body['enabled']) is not bool):
        raise ValueError('translation worker enablement unavailable')
    return body['enabled']


def register_translation_route(app, *, send=socket_request):
    slots = BoundedSemaphore(MAX_CONCURRENT)

    @app.post(ROUTE)
    @app.post(TTS_ROUTE)
    @app.post(IMAGE_LAYOUT_ROUTE)
    async def translate(request: Request):
        tts = request.url.path == TTS_ROUTE
        layout = request.url.path == IMAGE_LAYOUT_ROUTE

        def render(status, body):
            if tts and status == 200:
                try:
                    if body['version'] != TTS_VERSION:
                        raise ValueError('invalid TTS version')
                    audio = b64decode(body['audio'], validate=True)
                    if not 0 < len(audio) <= MAX_TTS_STAMPED_WAV:
                        raise ValueError('invalid TTS audio size')
                except (KeyError, TypeError, ValueError):
                    status, body = 502, _error('provider_unavailable')
                else:
                    return Response(audio, media_type='audio/wav', headers={'Cache-Control': 'no-store'})
            if tts:
                body = dict(body, version=TTS_VERSION)
            elif layout:
                body = dict(body, version=IMAGE_LAYOUT_VERSION)
            return JSONResponse(body, status_code=status, headers={'Cache-Control': 'no-store'})

        provided = request.headers.getlist('authorization')
        if (len(provided) != 1 or not provided[0].startswith('Bearer ')
                or not _token_valid(provided[0][7:].encode('utf-8'))):
            return render(401, _error('sign_in_required'))
        if request.headers.get('content-type', '').partition(';')[0].strip().lower() != 'application/json':
            return render(400, _error('invalid_request'))
        if not slots.acquire(blocking=False):
            return render(503, _error('unavailable'))
        try:
            data = bytearray()
            async for chunk in request.stream():
                if len(data) + len(chunk) > MAX_BODY:
                    return render(413, _error('request_too_large'))
                data.extend(chunk)
            if tts:
                status, body = await run_in_threadpool(send, provided[0][7:], bytes(data), tts=True)
            elif layout:
                status, body = await run_in_threadpool(send, provided[0][7:], bytes(data), layout=True)
            else:
                status, body = await run_in_threadpool(send, provided[0][7:], bytes(data))
            return render(status, body)
        except (ClientDisconnect, OSError, ValueError):
            return render(503, _error('unavailable'))
        finally:
            slots.release()


def _dispatch(relay, incoming, *, disabled, tts=False, layout=False):
    token = incoming.readline(TOKEN_LIMIT + 2)
    if not token.endswith(b'\n') or not _token_valid(token[:-1]):
        raise TranslationError(401, 'sign_in_required')
    token = token[:-1].decode('ascii')
    owner = relay.authorize(token) if relay is not None else None
    size = int.from_bytes(incoming.read(4), 'big')
    if not 0 < size <= MAX_BODY:
        raise TranslationError(413, 'request_too_large')
    raw = incoming.read(size)
    if len(raw) != size:
        raise TranslationError(400, 'invalid_request')
    if relay is None:
        # Receive the bounded packet before replying so a media upload cannot
        # turn the intentional denial into a broken-pipe error at the API.
        if disabled:
            raise TranslationError(403, 'not_enabled')
        raise TranslationError(503, 'unavailable')
    if tts:
        return relay.synthesize(token, TtsInput.read(raw), owner)
    return relay.translate(token, TranslationInput.read(raw, layout=layout), owner)


@contextmanager
def translation_socket(relay, *, path=SOCKET, disabled=False, tts_enabled=False, layout_enabled=False):
    """Copy neither the supplier key nor the shared budget writer into the API."""
    root = path.parent
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError('owned_private_translation_socket_directory_required')
    slots = BoundedSemaphore(MAX_CONCURRENT)

    class Handler(StreamRequestHandler):
        def handle(self):
            operation = b''
            self.request.settimeout(5)
            if not slots.acquire(blocking=False):
                status, body = 503, _error('unavailable')
            else:
                try:
                    operation = self.rfile.read(1)
                    if operation == b'\x00':
                        status, body = 200, dict(version=STATE_VERSION, enabled=relay is not None)
                    elif operation == b'\x01':
                        status, body = 200, _dispatch(relay, self.rfile, disabled=disabled)
                    elif operation == b'\x02':
                        status, body = 200, _dispatch(relay if tts_enabled else None, self.rfile,
                                                      disabled=disabled or not tts_enabled, tts=True)
                    elif operation == b'\x03':
                        status, body = 200, _dispatch(relay if layout_enabled else None, self.rfile,
                                                      disabled=disabled or not layout_enabled, layout=True)
                    else:
                        raise TranslationError(400, 'invalid_request')
                except TranslationError as error:
                    status, body = error.status, _error(error.code)
                except TranslationLimit:
                    status, body = 429, _error('quota_exceeded')
                except TranslationDuplicate:
                    status, body = 409, _error('request_already_used')
                except (BudgetUnknown, CompositionUnavailable, psycopg.Error, sqlite3.Error, OSError, ValueError):
                    status, body = 503, _error('unavailable')
                finally:
                    slots.release()
            raw = json.dumps([status, body], ensure_ascii=False, separators=(',', ':')).encode()
            limit = MAX_TTS_RESPONSE if operation == b'\x02' else MAX_RESPONSE
            if len(raw) > limit:
                raw = json.dumps([502, _error('provider_unavailable')], separators=(',', ':')).encode()
            try:
                self.wfile.write(len(raw).to_bytes(4, 'big') + raw)
            except OSError:
                pass

    class Server(ThreadingUnixStreamServer):
        daemon_threads = True

    lock = os.open(root / 'translation.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.exists() or path.is_symlink():
            meta = path.lstat()
            if not stat.S_ISSOCK(meta.st_mode) or meta.st_uid != os.getuid():
                raise ValueError('invalid_previous_translation_socket')
            path.unlink()
        with Server(str(path), Handler) as server:
            path.chmod(0o600)
            thread = Thread(target=server.serve_forever, daemon=True, name='translation-relay')
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()
                path.unlink()


@contextmanager
def active_translation(runtime, authorization_guard):
    raw = os.environ.get(TRANSLATION_INTERNAL_SUBJECTS)
    relay = None
    if raw is not None:
        try:
            # #2565: formal pool subjects may stand beside the cohort; the translation allowance stays shared.
            subjects = configured_translation_subjects(raw, formal_pool())
            budget = AuthorizationBudget(HK_JOURNAL_ROOT, authorization_guard=authorization_guard, demo=True)
            checker = account_checker_for(runtime.auth, runtime.database(), selected_subjects=subjects)
            provider = DashScopeTranslation(os.environ['CJ_MODEL_API_KEY'])
            relay = TranslationRelay(checker, TranslationBudget(budget), provider, scope_for)
        except (BudgetUnknown, CompositionUnavailable, psycopg.Error, sqlite3.Error,
                KeyError, OSError, TypeError, ValueError):
            print('ALERT translation_relay_unavailable', file=sys.stderr, flush=True)
    with ExitStack() as stack:
        try:
            stack.enter_context(translation_socket(relay, disabled=raw is None,
                                                  tts_enabled=os.environ.get(TRANSLATION_TTS_ENABLED) == '1',
                                                  layout_enabled=os.environ.get(TRANSLATION_IMAGE_LAYOUT_ENABLED) == '1'))
        except (OSError, ValueError):
            if raw is not None and relay is not None:
                print('ALERT translation_relay_unavailable', file=sys.stderr, flush=True)
        yield
