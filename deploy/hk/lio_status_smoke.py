"""Signed-in smoke of LIO-timeline-status.1 (GET /v4/lio/timeline/status) for one invited account. Read only.

Checks what the unauthenticated 401 cannot: the caller's own conversation answers 200 with exactly the contract fields,
another account's conversation identifier answers 400, and a burst beyond the per-account limit answers 429 quota.
It sends about 45 GET requests to the probe and nothing else: no message, no model, no map service, no write.

Output is status codes, field names, value types and counts only. Never printed: the token, conversation or message
identifiers, any value of the response.

    python3 -B deploy/hk/lio_status_smoke.py --base https://<api host> --token-file <0600 file holding the bearer token> \
        --foreign-conversation-id <another account's lio-dialogue-… identifier>

Exit status 0 when every check passes, 1 otherwise.
"""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import urllib.parse

PATH = '/v4/lio/timeline/status'
VERSION = 'LIO-timeline-status.1'
FIELDS = ('conversation_id', 'latest', 'version')
LATEST = ('message_id', 'position', 'revision', 'settled')
CONVERSATION = re.compile(r'lio-dialogue-[0-9a-f]{32}')
BURST = 80   # the contract allows 12 in a burst and 6 per second: 80 needs under ~140 ms a request to reach the limit


def read_token(path):
    path = Path(path)
    mode = os.stat(path).st_mode
    if not stat.S_ISREG(mode) or stat.S_IMODE(mode) & 0o077:
        raise SystemExit('token file must be a regular file readable by its owner only (0600)')
    token = path.read_text(encoding='utf-8').strip()
    if not token or any(c.isspace() for c in token):
        raise SystemExit('token file must hold one bearer token')
    return token


def http_get(base, timeout=15):
    """One kept-alive HTTPS connection (so the burst is not slowed by a handshake per request); redirects are not followed."""
    url = urllib.parse.urlsplit(base)
    if url.scheme != 'https' or not url.hostname or url.path not in ('', '/') or url.query or url.fragment:
        raise SystemExit('--base must be https://<host>[:port] without a path')
    state = {}

    def connection(fresh=False):
        if fresh or 'c' not in state:
            if 'c' in state:
                state['c'].close()
            state['c'] = http.client.HTTPSConnection(url.hostname, url.port or 443, timeout=timeout)
        return state['c']

    def get(query, token):
        headers = {} if token is None else {'Authorization': 'Bearer ' + token}
        for attempt in (0, 1):
            try:
                c = connection(fresh=attempt == 1)
                c.request('GET', PATH + query, headers=headers)
                response = c.getresponse()
                body = response.read(65536)
                return response.status, body, {k.lower(): v for k, v in response.getheaders()}
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
                if attempt:
                    raise
    return get


def _json(body):
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None


def _shape(value):
    """Field names and value types only."""
    if not isinstance(value, dict):
        return type(value).__name__
    return {key: _shape(item) if isinstance(item, dict) else type(item).__name__ for key, item in sorted(value.items())}


def _own_ok(status, body, headers):
    value = _json(body)
    if status != 200 or not isinstance(value, dict) or tuple(sorted(value)) != FIELDS or value['version'] != VERSION:
        return False
    if headers.get('cache-control') != 'no-store':
        return False
    if value['conversation_id'] is None:
        return value['latest'] is None
    if not isinstance(value['conversation_id'], str) or CONVERSATION.fullmatch(value['conversation_id']) is None:
        return False
    latest = value['latest']
    if latest is None:
        return True
    return (isinstance(latest, dict) and tuple(sorted(latest)) == LATEST and isinstance(latest['message_id'], str)
            and type(latest['position']) is int and latest['position'] >= 1
            and type(latest['revision']) is int and latest['revision'] >= 0 and type(latest['settled']) is bool)


def run(get, token, foreign, *, pause=time.sleep, out=print, clock=time.monotonic):
    """Each check prints one line: PASS/FAIL, the check name, status codes and the response shape. Returns all passed."""
    results = []

    def report(name, ok, **facts):
        results.append(ok)
        out(' '.join(['PASS' if ok else 'FAIL', name] + [key + '=' + json.dumps(value, sort_keys=True, separators=(',', ':'))
                                                          for key, value in facts.items()]))

    status, body, _ = get('', None)
    report('no_token', status == 401, status=status)

    status, body, headers = get('', token)
    value = _json(body)
    report('own_default', _own_ok(status, body, headers), status=status, shape=_shape(value),
           cache=headers.get('cache-control'))
    own = value.get('conversation_id') if isinstance(value, dict) else None

    if own is None:
        report('own_explicit', False, reason='no conversation yet: send one Lio message with this account first')
    elif not isinstance(own, str) or CONVERSATION.fullmatch(own) is None:
        report('own_explicit', False, reason='the server returned a malformed conversation identifier')
    else:
        status, body, headers = get('?conversation_id=' + own, token)
        explicit = _json(body)
        same = isinstance(explicit, dict) and explicit.get('conversation_id') == own
        report('own_explicit', _own_ok(status, body, headers) and same, status=status, shape=_shape(explicit),
               same_conversation=same)

    if CONVERSATION.fullmatch(foreign or '') is None:
        report('foreign', False, reason='--foreign-conversation-id must be lio-dialogue-<32 hex>')
    elif foreign == own:
        report('foreign', False, reason='the foreign identifier is this account\'s own conversation')
    else:
        status, body, _ = get('?conversation_id=' + foreign, token)
        value = _json(body)
        report('foreign', status == 400 and not (isinstance(value, dict) and 'latest' in value), status=status,
               shape=_shape(value))

    pause(3)   # let the account's bucket refill (6 per second) before the burst
    statuses = []
    quota = True
    started = clock()
    for _ in range(BURST):
        status, body, _ = get('', token)
        statuses.append(status)
        if status == 429:
            quota = quota and _json(body) == {'failure': 'quota'}
    rate = round(BURST / max(clock() - started, 1e-6), 1)
    counts = {str(code): statuses.count(code) for code in sorted(set(statuses))}
    facts = dict(requests=BURST, per_second=rate, counts=counts, quota_body=quota)
    if 429 not in statuses and rate < 12:
        # Too slow to empty a 12-token bucket refilled at 6 per second: inconclusive, not a server fault.
        facts['reason'] = 'too slow to reach the limit: run it next to the server'
    report('burst', statuses[0] == 200 and 429 in statuses and set(statuses) <= {200, 429} and quota, **facts)
    return all(results)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--base', required=True, help='https://<api host>, without the path')
    parser.add_argument('--token-file', required=True)
    parser.add_argument('--foreign-conversation-id', required=True)
    args = parser.parse_args(argv)
    get, token = http_get(args.base), read_token(args.token_file)
    try:
        return 0 if run(get, token, args.foreign_conversation_id) else 1
    except Exception as error:   # a network or protocol error: its type only (a message could carry the request path)
        print('FAIL error type=' + type(error).__name__)
        return 1


if __name__ == '__main__':
    sys.exit(main())
