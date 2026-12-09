"""The account's separate consent to having its chats read to improve Lio (#2790, E-4 #2649).

Privacy policy 1.3 (#2775): a de-identified sample of Lio chats is read by staff and analysed with Anthropic's model in
the United States. PIPL art. 39 needs the account's separate consent for that, so the App asks once and the choice can
be changed at any time under Me -> Privacy. Saying no changes nothing else: no route reads this record to decide
anything. Its only reader besides the account itself is the sample export, which takes an account only while its
last record is `granted` for the current consent text version (`consented_scopes`).

The record is the server's own, append-only (migration 0070, same rules as 0060 memory consent) and written by the
account itself through `PUT /v1/lio/chat-review/consent`. Every read fails closed: a read that cannot be completed
counts as not consented.
"""
import json
import logging
import re

from cj_message.domain import InvalidInput, unique_fields
from cj_message.postgres import Repository

VERSION = 'LIO-chat-review-consent.1'
STATES = ('granted', 'withdrawn')
_TEXT_VERSION = re.compile(r'[A-Za-z0-9._:-]{1,64}')
_REQUEST_ID = re.compile(r'[A-Za-z0-9._:-]{1,128}')
_LOGGER = logging.getLogger(__name__)


class Conflict(Exception):
    """The request id was used for a different consent change."""


class ConsentStore:
    """Reads and appends one account's consent records through the account-scoped connection."""

    def __init__(self, database):
        self.database = database

    def _transaction(self, scope):
        return Repository(lambda: self.database.connect(scope), scope).transaction()

    @staticmethod
    def _current(cur, scope):
        row = cur.execute('SELECT seq,state,consent_text_version,changed_at FROM cj_lio_chat_review_consent '
                          'WHERE scope=%s ORDER BY seq DESC LIMIT 1', (scope,)).fetchone()
        return None if row is None else dict(seq=row[0], state=row[1], consent_text_version=row[2], changed_at=row[3])

    def current(self, scope):
        """{recorded, state, consent_text_version, changed_at}; an account with no record is not consented."""
        with self._transaction(scope) as tx:
            row = self._current(tx.cur, scope)
        if row is None:
            return dict(recorded=False, state='withdrawn', consent_text_version=None, changed_at=None)
        return dict(recorded=True, state=row['state'], consent_text_version=row['consent_text_version'],
                    changed_at=row['changed_at'])

    def granted(self, scope):
        """True only while the last record says granted (any text version). Any failure to read it is a refusal."""
        try:
            return self.current(scope)['state'] == 'granted'
        except Exception as error:
            _LOGGER.warning('lio_chat_review_consent_unreadable error=%s', type(error).__name__)
            return False

    def record(self, scope, state, consent_text_version, request_id):
        """Append a change and return the current state. The same request id again returns the same
        change; a different change under an old request id is a Conflict; asking for the state the
        account is already in writes nothing, except a grant of another text version, which is appended."""
        with self._transaction(scope) as tx:
            # #2068: the Lio dialogue repository never provisions the account's message scope, so a brand-new account
            # that answers the consent question before its first message had no row to lock and got 503 forever. The
            # boundary has already admitted this account; create its empty namespace row the way the travel and service
            # paths do (no business rows; a retired account is still refused by the scope policies).
            tx.cur.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
            tx.lock_scope()
            old = tx.cur.execute('SELECT seq,state,consent_text_version FROM cj_lio_chat_review_consent '
                                 'WHERE scope=%s AND request_id=%s', (scope, request_id)).fetchone()
            if old is not None:
                if (old[1], old[2]) != (state, consent_text_version):
                    raise Conflict('request id used for another consent change')
                return self._shape(self._current(tx.cur, scope))
            last = self._current(tx.cur, scope)
            # A grant of another text version is a new consent (the export only counts the current version).
            if (last is None or last['state'] != state
                    or (state == 'granted' and last['consent_text_version'] != consent_text_version)):
                tx.cur.execute('INSERT INTO cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) '
                               'VALUES(%s,%s,%s,%s,%s)',
                               (scope, 1 if last is None else last['seq'] + 1, state, consent_text_version, request_id))
                last = self._current(tx.cur, scope)
            return self._shape(last)

    @staticmethod
    def _shape(row):
        return dict(recorded=True, state=row['state'], consent_text_version=row['consent_text_version'],
                    changed_at=row['changed_at'])


def parse_request(raw):
    """A strict PUT body, or ValueError."""
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (UnicodeError, ValueError, InvalidInput, RecursionError) as error:
        raise ValueError('invalid chat review consent request') from error
    if (type(value) is not dict or value.keys() != {'version', 'state', 'consent_text_version', 'request_id'}
            or value['version'] != VERSION or value['state'] not in STATES
            or type(value['consent_text_version']) is not str or _TEXT_VERSION.fullmatch(value['consent_text_version']) is None
            or type(value['request_id']) is not str or _REQUEST_ID.fullmatch(value['request_id']) is None):
        raise ValueError('invalid chat review consent request')
    return value['state'], value['consent_text_version'], value['request_id']


def wire(state):
    """The response body for a store result."""
    value = dict(version=VERSION, state=state['state'], recorded=state['recorded'],
                 consent_text_version=state['consent_text_version'])
    value['changed_at'] = None if state['changed_at'] is None else state['changed_at'].isoformat(timespec='milliseconds')
    return value


def register_lio_chat_review_consent_routes(app, boundary, store):
    """`boundary` is the Lio dialogue boundary (admission and the signed account); `store` a ConsentStore."""
    from fastapi import Request
    from starlette.concurrency import run_in_threadpool
    from cj_message.auth_boundary import AccessBlocked, IdentityChanged
    from .lio_dialogue_routes import _failure, _json
    from .message_routes import BodyError, _read_body, _token

    async def handle(request, write):
        token = _token(request)
        if token is None:
            return _failure(401)
        if request.scope['query_string']:
            return _failure(400)
        try:
            change = parse_request(await _read_body(request, 4096)) if write else None

            def operate(context):
                return store.record(context.scope, *change) if write else store.current(context.scope)

            return _json(wire(await run_in_threadpool(boundary.with_history_context, token, operate)))
        except BodyError as error:
            return _failure(error.status)
        except (ValueError, UnicodeError):
            return _failure(400)
        except Conflict:
            return _failure(409)
        except (AccessBlocked, IdentityChanged):
            return _failure(403)
        except Exception:
            return _failure(503)

    @app.put('/v1/lio/chat-review/consent')
    async def put_consent(request: Request):
        return await handle(request, True)

    @app.get('/v1/lio/chat-review/consent')
    async def get_consent(request: Request):
        return await handle(request, False)


# The export's read (#2790 with E1): every account whose last record is `granted` for exactly this consent text
# version, with that record's database time (only chats after it are read). Runs as a role that sees every scope (the
# HK operator role), in the caller's REPEATABLE READ READ ONLY transaction, the same snapshot as the chats it reads.
CONSENTED = ('SELECT scope,changed_at FROM (SELECT DISTINCT ON (scope) scope,state,consent_text_version,changed_at '
             'FROM cj_lio_chat_review_consent ORDER BY scope,seq DESC) last '
             "WHERE state='granted' AND consent_text_version=%s")
SEES_EVERY_SCOPE = 'SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user'


def consented_scopes(cur, consent_text_version):
    """{scope: changed_at of its last record} for the scopes consenting to this text version. `cur` must see every scope: the table has FORCE ROW LEVEL
    SECURITY, so any other role reads zero rows, which would look like "nobody consented"; refuse instead."""
    if type(consent_text_version) is not str or _TEXT_VERSION.fullmatch(consent_text_version) is None:
        raise ValueError('invalid consent text version')
    if cur.execute(SEES_EVERY_SCOPE).fetchone() != (True,):
        raise RuntimeError('chat_review_consent_role_does_not_see_every_scope')
    return {row[0]: row[1] for row in cur.execute(CONSENTED, (consent_text_version,)).fetchall()}
