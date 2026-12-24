"""Public read-only operational notice endpoint (GET /v1/notice; Refs #3021).

Configuration comes solely from operator-managed environment or a read-only JSON
file:
  - CJ_PUBLIC_NOTICE_JSON: inline JSON object string (takes precedence when non-blank)
  - CJ_PUBLIC_NOTICE_FILE: path to a UTF-8 regular JSON file (read per request)

Returns HTTP 200 {"notice": ...} when an active notice is configured and valid,
or HTTP 200 {"notice": null} whenever unconfigured, malformed, unreadable, not yet
started, or expired. Never requires authentication, never accesses the database,
and never raises or blocks any login/business path.
"""
from datetime import datetime, timezone
import json
import os
import stat

from cj_strict_json import reject_duplicates
from fastapi import Request
from fastapi.responses import JSONResponse

NOTICE_ENV = 'CJ_PUBLIC_NOTICE_JSON'
NOTICE_FILE_ENV = 'CJ_PUBLIC_NOTICE_FILE'
MAX_NOTICE_BYTES = 16384
MAX_ID_CHARS = 128
MAX_TITLE_CHARS = 200
MAX_BODY_CHARS = 2000
ALLOWED_SEVERITIES = frozenset({'info', 'warning'})
REQUIRED_TEXT_FIELDS = ('id', 'title_en', 'title_zh', 'body_en', 'body_zh')
ALLOWED_FIELDS = frozenset((*REQUIRED_TEXT_FIELDS, 'starts_at', 'ends_at', 'severity'))
EMPTY_RESPONSE = {'notice': None}
NO_STORE_HEADERS = {'Cache-Control': 'no-store'}


def _parse_timestamp(value):
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError('timestamp must be a string or null')
    text = value.strip()
    if not text:
        raise ValueError('timestamp must not be blank')
    if text.endswith(('Z', 'z')):
        text = text[:-1] + '+00:00'
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('timestamp must include a timezone offset')
    return parsed.astimezone(timezone.utc)


def _format_timestamp(value):
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def _bounded_text(value, limit):
    if type(value) is not str:
        raise ValueError('text field must be a string')
    text = value.strip()
    if not text or len(text) > limit:
        raise ValueError('text field empty or too long')
    return text


def _read_notice_bytes():
    inline = os.environ.get(NOTICE_ENV)
    if inline is not None and inline.strip():
        raw = inline.encode('utf-8')
        if len(raw) > MAX_NOTICE_BYTES:
            return None
        return raw
    file_path = os.environ.get(NOTICE_FILE_ENV)
    if not file_path or not file_path.strip():
        return None
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(file_path.strip(), flags)
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode):
            return None
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, MAX_NOTICE_BYTES + 1 - total)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_NOTICE_BYTES:
                return None
            chunks.append(chunk)
        return b''.join(chunks)
    finally:
        os.close(fd)


def parse_public_notice(raw, *, now=None):
    """Validate raw JSON bytes and return the normalized active notice dict, or None."""
    if not raw or len(raw) > MAX_NOTICE_BYTES:
        return None
    try:
        data = json.loads(
            raw.decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate notice field'),
        )
        if type(data) is not dict:
            return None
        if set(data) - ALLOWED_FIELDS:
            return None
        notice_id = _bounded_text(data.get('id'), MAX_ID_CHARS)
        title_en = _bounded_text(data.get('title_en'), MAX_TITLE_CHARS)
        title_zh = _bounded_text(data.get('title_zh'), MAX_TITLE_CHARS)
        body_en = _bounded_text(data.get('body_en'), MAX_BODY_CHARS)
        body_zh = _bounded_text(data.get('body_zh'), MAX_BODY_CHARS)
        severity = data.get('severity', 'info')
        if type(severity) is not str or severity not in ALLOWED_SEVERITIES:
            return None
        starts_at = _parse_timestamp(data.get('starts_at'))
        ends_at = _parse_timestamp(data.get('ends_at'))
        if starts_at is not None and ends_at is not None and starts_at > ends_at:
            return None
    except (OSError, UnicodeDecodeError, ValueError, TypeError, RecursionError):
        return None

    current = datetime.now(timezone.utc) if now is None else now
    if current.tzinfo is None or current.utcoffset() is None:
        return None
    current_utc = current.astimezone(timezone.utc)
    if starts_at is not None and current_utc < starts_at:
        return None
    if ends_at is not None and current_utc >= ends_at:
        return None
    return {
        'id': notice_id,
        'title_en': title_en,
        'title_zh': title_zh,
        'body_en': body_en,
        'body_zh': body_zh,
        'starts_at': _format_timestamp(starts_at),
        'ends_at': _format_timestamp(ends_at),
        'severity': severity,
    }


def load_active_public_notice(*, clock=None):
    """Read the configured notice source safely; return None on any missing/invalid/error state."""
    try:
        raw = _read_notice_bytes()
        if raw is None:
            return None
        now = datetime.now(timezone.utc) if clock is None else clock()
        return parse_public_notice(raw, now=now)
    except Exception:
        return None


def register_public_notice_routes(app, *, clock=None):
    """Register the unauthenticated read-only GET /v1/notice route."""
    @app.get('/v1/notice')
    async def public_notice(_request: Request):
        notice = load_active_public_notice(clock=clock)
        body = EMPTY_RESPONSE if notice is None else {'notice': notice}
        return JSONResponse(body, status_code=200, headers=NO_STORE_HEADERS)
