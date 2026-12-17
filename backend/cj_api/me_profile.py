"""The account's setup profile: GET and PUT /v4/me/profile (ME-PROFILE.1, contracts/me/ME-PROFILE-V1.md, build 101).

What Lio calls the traveler, birth year and month (never the day), the help topics they picked, and the needs they
ticked. A need can reveal health, religion or companions, so it is stored only with the consent text version the App
showed and the database's time of that consent; removing a need removes both.

`CJ_ME_PROFILE` is `off` by default: none of these routes is registered (404). The account comes from the signed token
alone and every statement runs on the account-scoped connection (migration 0072: FORCE ROW LEVEL SECURITY). Nothing here
is logged, and no other module reads the table.
"""
from datetime import datetime, timezone
import json
import logging
import os
import re
import unicodedata

from cj_message.domain import InvalidInput, unique_fields
from cj_message.postgres import Repository

VERSION = 'ME-PROFILE.1'
SWITCH = 'CJ_ME_PROFILE'
MIN_AGE_KEY = 'CJ_ME_PROFILE_MIN_AGE'
DEFAULT_MIN_AGE = 18  # privacy policy 1.6, section 9
MODES = ('off', 'on')
HELP_WITH = ('plan_trip', 'translate', 'pay_transport', 'food', 'emergency')
NEEDS = ('vegetarian', 'halal', 'allergy', 'reduced_mobility', 'with_children', 'with_seniors', 'other')
FIELDS = ('preferred_name', 'birth_year_month', 'help_with', 'needs', 'needs_other')
NAME_MAX, OTHER_MAX, MAX_BODY_BYTES = 30, 60, 4096
_TEXT_VERSION = re.compile(r'[A-Za-z0-9._:-]{1,64}')
_YEAR_MONTH = re.compile(r'((?:19|20)[0-9]{2})-(0[1-9]|1[0-2])')
_audit = logging.getLogger('cj_usage.audit')


class Invalid(ValueError):
    status, code = 400, 'invalid'


class ConsentRequired(ValueError):
    status, code = 400, 'consent_required'


class UnderMinAge(ValueError):
    status, code = 422, 'under_min_age'


def profile_enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in MODES:
        _audit.warning('ME_PROFILE_SWITCH_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def min_age():
    """13..120; absent or anything else is the policy's 18."""
    value = os.environ.get(MIN_AGE_KEY)
    if value is None:
        return DEFAULT_MIN_AGE
    if re.fullmatch(r'[0-9]{2,3}', value) is None or not 13 <= int(value) <= 120:
        _audit.warning('ME_PROFILE_MIN_AGE_INVALID value_length=%d used=%d', len(value), DEFAULT_MIN_AGE)
        return DEFAULT_MIN_AGE
    return int(value)


def _text(value, limit):
    if value is None:
        return None
    if type(value) is not str:
        raise Invalid
    value = value.strip()
    # Cc: control characters; Cs: lone surrogates; Zl/Zp: line and paragraph separators.
    if not 1 <= len(value) <= limit or any(unicodedata.category(c) in ('Cc', 'Cs', 'Zl', 'Zp') for c in value):
        raise Invalid
    return value


def _codes(value, allowed):
    if (type(value) is not list or any(type(c) is not str or c not in allowed for c in value)
            or len(set(value)) != len(value)):
        raise Invalid
    return [c for c in allowed if c in value]


def parse_request(raw, *, now, minimum):
    """(changes, consent_text_version or None) of a strict PUT body. `changes` holds only the keys the body named."""
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (UnicodeError, ValueError, InvalidInput, RecursionError) as error:
        raise Invalid from error
    if (type(value) is not dict or value.get('version') != VERSION
            or not value.keys() <= {'version', 'consent_text_version', *FIELDS} or not value.keys() & set(FIELDS)):
        raise Invalid
    consent = value.get('consent_text_version')
    if 'consent_text_version' in value and (type(consent) is not str or _TEXT_VERSION.fullmatch(consent) is None):
        raise Invalid
    changes = {}
    if 'preferred_name' in value:
        changes['preferred_name'] = _text(value['preferred_name'], NAME_MAX)
    if 'help_with' in value:
        changes['help_with'] = _codes(value['help_with'], HELP_WITH)
    if 'needs' in value:
        changes['needs'] = _codes(value['needs'], NEEDS)
    if 'needs_other' in value:
        changes['needs_other'] = _text(value['needs_other'], OTHER_MAX)
    if 'birth_year_month' in value:
        born = value['birth_year_month']
        if born is not None:
            match = _YEAR_MONTH.fullmatch(born) if type(born) is str else None
            if match is None:
                raise Invalid
            months = (now.year - int(match[1])) * 12 + now.month - int(match[2])
            if months < 0:
                raise Invalid
            # Only year and month are known, so the birthday month itself does not count as reached.
            if months <= minimum * 12:
                raise UnderMinAge
        changes['birth_year_month'] = born
    return changes, consent


_EMPTY = dict(preferred_name=None, birth_year_month=None, help_with=[], needs={}, needs_other=None, updated_at=None)


def _stamp(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec='milliseconds')


def merge(old, changes, consent, stamp):
    """The row after `changes`. A new need, or new words under `other`, is a new consent; a kept need keeps its own."""
    new = dict(old, **{k: v for k, v in changes.items() if k != 'needs'})
    codes = changes.get('needs', [c for c in NEEDS if c in old['needs']])
    if 'other' not in codes:
        if changes.get('needs_other') is not None:
            raise Invalid
        new['needs_other'] = None
    reworded = new['needs_other'] is not None and new['needs_other'] != old['needs_other']
    needs = {}
    for code in codes:
        if code in old['needs'] and not (code == 'other' and reworded):
            needs[code] = old['needs'][code]
        else:
            if consent is None:
                raise ConsentRequired
            needs[code] = dict(consented_at=stamp, consent_text_version=consent)
    new['needs'] = needs
    return new


class ProfileStore:
    """Reads and writes one account's row through the account-scoped connection."""

    def __init__(self, database):
        self.database = database

    def _transaction(self, scope):
        return Repository(lambda: self.database.connect(scope), scope).transaction()

    @staticmethod
    def _current(cur, scope):
        row = cur.execute('SELECT preferred_name,birth_year_month,help_with,needs,needs_other,updated_at '
                          'FROM cj_traveler_profile WHERE scope=%s', (scope,)).fetchone()
        if row is None:
            return dict(_EMPTY)
        return dict(zip((*FIELDS, 'updated_at'), row))

    def read(self, scope):
        with self._transaction(scope) as tx:
            return self._current(tx.cur, scope)

    def write(self, scope, changes, consent):
        with self._transaction(scope) as tx:
            # As in #2068: a brand-new account has no message scope row yet, and the setup step is its first write.
            # The boundary has already admitted it; a retired account is still refused by the scope policies.
            tx.cur.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
            tx.lock_scope()
            old = self._current(tx.cur, scope)
            now = tx.cur.execute('SELECT clock_timestamp()').fetchone()[0]
            new = merge(old, changes, consent, _stamp(now))
            if all(new[k] == old[k] for k in FIELDS):
                return old
            tx.cur.execute(
                'INSERT INTO cj_traveler_profile AS p(scope,preferred_name,birth_year_month,help_with,needs,needs_other,updated_at) '
                'VALUES(%s,%s,%s,%s,%s::jsonb,%s,%s) ON CONFLICT(scope) DO UPDATE SET preferred_name=excluded.preferred_name,'
                'birth_year_month=excluded.birth_year_month,help_with=excluded.help_with,needs=excluded.needs,'
                'needs_other=excluded.needs_other,updated_at=excluded.updated_at',
                (scope, new['preferred_name'], new['birth_year_month'], new['help_with'], json.dumps(new['needs']),
                 new['needs_other'], now))
            return self._current(tx.cur, scope)


def wire(row, minimum):
    """The response body for a stored row."""
    return dict(version=VERSION, preferred_name=row['preferred_name'], birth_year_month=row['birth_year_month'],
                help_with=[c for c in HELP_WITH if c in row['help_with']],
                needs=[dict(code=c, consented_at=row['needs'][c]['consented_at'],
                            consent_text_version=row['needs'][c]['consent_text_version'])
                       for c in NEEDS if c in row['needs']],
                needs_other=row['needs_other'],
                updated_at=None if row['updated_at'] is None else _stamp(row['updated_at']),
                min_age=minimum)


def register_me_profile_routes(app, boundary, database, clock=lambda: datetime.now(timezone.utc)):
    """Registers the two routes, only while CJ_ME_PROFILE is `on`. `boundary` is the Lio dialogue boundary."""
    if not profile_enabled():
        return
    from fastapi import Request
    from starlette.concurrency import run_in_threadpool
    from cj_message.auth_boundary import AccessBlocked, IdentityChanged
    from .message_routes import BodyError, _read_body, _token

    store, minimum = ProfileStore(database), min_age()

    def answer(value, status=200):
        from fastapi.responses import JSONResponse
        return JSONResponse(value, status_code=status, headers={'Cache-Control': 'no-store'})

    def failure(status, code='unavailable', **extra):
        return answer(dict(failure=code, **extra), status)

    async def handle(request, write):
        token = _token(request)
        if token is None:
            return failure(401)
        if request.scope['query_string']:
            return failure(400, 'invalid')
        try:
            raw = await _read_body(request, MAX_BODY_BYTES) if write else None

            def operate(context):
                # The body is judged only after the account was admitted, so an outsider learns nothing from it.
                if not write:
                    return store.read(context.scope)
                return store.write(context.scope, *parse_request(raw, now=clock(), minimum=minimum))

            return answer(wire(await run_in_threadpool(boundary.with_history_context, token, operate), minimum))
        except BodyError as error:
            return failure(error.status)
        except UnderMinAge as error:
            return failure(error.status, error.code, min_age=minimum)
        except (Invalid, ConsentRequired) as error:
            return failure(error.status, error.code)
        except (AccessBlocked, IdentityChanged):
            return failure(403)
        except Exception:
            return failure(503)

    @app.put('/v4/me/profile')
    async def put_profile(request: Request):
        return await handle(request, True)

    @app.get('/v4/me/profile')
    async def get_profile(request: Request):
        return await handle(request, False)


# ---- the preset avatar (ME-AVATAR.1, contracts/me/ME-AVATAR-V1.md, #3378) --------------------------------------------
# A column of the same row (migration 0075) behind its own switch and its own path: nothing above reads it, so this
# code on a database without 0075 leaves /v4/me/profile as it was.

AVATAR_VERSION = 'ME-AVATAR.1'
AVATAR_SWITCH = 'CJ_ME_AVATAR'
AVATARS = ('panda', 'monkey', 'koi', 'crane', 'lantern', 'xiaolongbao', 'train', 'teapot',
           'dragon', 'rabbit', 'cat', 'yak', 'tiger', 'deer', 'camel', 'swallow')
AVATAR_MAX_BODY_BYTES = 256


def avatar_enabled():
    value = os.environ.get(AVATAR_SWITCH, 'off')
    if value not in MODES:
        _audit.warning('ME_AVATAR_SWITCH_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def parse_avatar_request(raw):
    """The code, or None for "no avatar", of a strict PUT body."""
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (UnicodeError, ValueError, InvalidInput, RecursionError) as error:
        raise Invalid from error
    if type(value) is not dict or value.keys() != {'version', 'avatar_id'} or value['version'] != AVATAR_VERSION:
        raise Invalid
    chosen = value['avatar_id']
    if chosen is not None and (type(chosen) is not str or chosen not in AVATARS):
        raise Invalid
    return chosen


class AvatarStore:
    """Reads and writes one account's avatar code through the account-scoped connection."""

    def __init__(self, database, *, before_commit=None):
        self.database = database
        self.before_commit = before_commit

    def _transaction(self, scope):
        return Repository(lambda: self.database.connect(scope), scope).transaction()

    def read(self, scope):
        with self._transaction(scope) as tx:
            row = tx.cur.execute('SELECT avatar_id FROM cj_traveler_profile WHERE scope=%s', (scope,)).fetchone()
            return None if row is None else row[0]

    def write(self, scope, chosen):
        with self._transaction(scope) as tx:
            if chosen is None:
                # Removing what was never there creates no row.
                tx.cur.execute('UPDATE cj_traveler_profile SET avatar_id=NULL WHERE scope=%s', (scope,))
            else:
                tx.cur.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
                tx.lock_scope()
                # An avatar can predate the first profile edit. Keep any existing profile time.
                tx.cur.execute('INSERT INTO cj_traveler_profile(scope,avatar_id,updated_at) VALUES(%s,%s,NULL) '
                               'ON CONFLICT(scope) DO UPDATE SET avatar_id=excluded.avatar_id', (scope, chosen))
            if self.before_commit is not None:
                self.before_commit(tx)
            return chosen


def register_me_avatar_routes(app, boundary, database):
    """Registers GET and PUT /v4/me/avatar, only while CJ_ME_AVATAR is `on`. `boundary` is the Lio dialogue boundary."""
    if not avatar_enabled():
        return
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool
    from cj_auth.interfaces import AdmissionStatus
    from cj_message.auth_boundary import AccessBlocked, IdentityChanged
    from .message_routes import BodyError, _read_body, _token

    def answer(value, status=200):
        return JSONResponse(value, status_code=status, headers={'Cache-Control': 'no-store'})

    def failure(status, code='unavailable'):
        return answer(dict(failure=code), status)

    async def handle(request, write):
        token = _token(request)
        if token is None:
            return failure(401)
        if request.scope['query_string']:
            return failure(400, 'invalid')
        try:
            raw = await _read_body(request, AVATAR_MAX_BODY_BYTES) if write else None

            def operate(context):
                # The body is judged only after the account was admitted, as for the profile.
                if not write:
                    return AvatarStore(database).read(context.scope)

                def before_commit(tx):
                    # Same bound transaction as the write. Keep the independent
                    # history return guard even after this check succeeds.
                    checker = boundary.checker
                    if boundary.checker_in_transaction is not None:
                        checker = boundary.checker_in_transaction(tx, context.scope)
                    decision = checker.check(token)
                    if decision.status is not AdmissionStatus.ALLOWED:
                        raise AccessBlocked(decision, 'commit')
                    if decision.principal != context.principal:
                        raise IdentityChanged('commit')

                return AvatarStore(database, before_commit=before_commit).write(context.scope, parse_avatar_request(raw))

            chosen = await run_in_threadpool(boundary.with_history_context, token, operate)
            return answer(dict(version=AVATAR_VERSION, avatar_id=chosen))
        except BodyError as error:
            return failure(error.status)
        except Invalid as error:
            return failure(error.status, error.code)
        except (AccessBlocked, IdentityChanged):
            return failure(403)
        except Exception:
            return failure(503)

    @app.put('/v4/me/avatar')
    async def put_avatar(request: Request):
        return await handle(request, True)

    @app.get('/v4/me/avatar')
    async def get_avatar(request: Request):
        return await handle(request, False)
