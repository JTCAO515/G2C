"""ME-AVATAR.1 (#3378) on a fresh restricted PG: scripts/pg_suites.py me_avatar.

Runtime SQL runs as cj_m1_runtime through the real LocalDatabase connection, the real auth boundary and the HTTP routes;
only fixtures and inspection use the cluster owner. Synthetic data only.
"""
import atexit
import json
import os
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import dev_auth  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, scope_for  # noqa: E402
from cj_api.local_worker_context import checker_for  # noqa: E402
from cj_api.me_profile import AvatarStore, ProfileStore, register_me_avatar_routes, register_me_profile_routes  # noqa: E402
from cj_message.auth_boundary import Boundary  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PATH = '/v4/me/avatar'
ALICE, BOB, ERIN = ('m4-synthetic-demo-' + c * 12 for c in 'abe')
DIR = ROOT / 'backend/migrations'


def expect(fn, *states):
    try:
        fn()
    except psycopg.Error as error:
        assert error.sqlstate in states, (states, error.sqlstate, str(error)[:200])
        return
    raise AssertionError('statement was allowed')


def main(config, conninfo):
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT max(version) FROM cj.schema_migrations').fetchone()[0] >= 75
    owner = lambda: psycopg.connect(**config)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
    alice, bob, erin = (scope_for(ISSUER, s) for s in (ALICE, BOB, ERIN))
    database = LocalDatabase(conninfo)

    def count(table, scope):
        with owner() as conn:
            return conn.execute(f'SELECT count(*) FROM {table} WHERE scope=%s', (scope,)).fetchone()[0]

    scratch = tempfile.mkdtemp(prefix='cj3378-')
    atexit.register(shutil.rmtree, scratch, True)
    auth = Path(scratch) / 'auth'
    dev_auth.init(auth, [ALICE, BOB])
    boundary = Boundary(checker_for(auth), lambda p: database.message_repository(scope_for(p.issuer, p.subject)),
                        lambda: 'unused')

    os.environ.pop('CJ_ME_AVATAR', None)
    closed = FastAPI()
    register_me_avatar_routes(closed, boundary, database)
    bearer = {'Authorization': 'Bearer ' + dev_auth.token(auth, ALICE, 30)}
    assert TestClient(closed).get(PATH, headers=bearer).status_code == 404
    assert TestClient(closed).put(PATH, content=b'{}', headers=bearer).status_code == 404
    print('PASS switch off: GET and PUT are 404')

    os.environ['CJ_ME_AVATAR'] = 'on'
    os.environ['CJ_ME_PROFILE'] = 'on'
    os.environ.pop('CJ_ME_PROFILE_MIN_AGE', None)
    app = FastAPI()
    register_me_avatar_routes(app, boundary, database)
    register_me_profile_routes(app, boundary, database)
    http = TestClient(app)
    octets = {'Content-Type': 'application/octet-stream'}

    def headers(subject):
        return {'Authorization': 'Bearer ' + dev_auth.token(auth, subject, 30)}

    def get(subject):
        return http.get(PATH, headers=headers(subject))

    def body(value):
        return json.dumps(dict(version='ME-AVATAR.1', avatar_id=value)).encode()

    def put(subject, value):
        return http.put(PATH, content=body(value), headers=dict(headers(subject), **octets))

    def wire(value):
        return dict(version='ME-AVATAR.1', avatar_id=value)

    down = (DIR / 'down/0075_traveler_avatar.down.sql').read_text()

    def read_profile():
        response = http.get('/v4/me/profile', headers=headers(ALICE))
        assert response.status_code == 200
        return response.json()

    def save_name(name):
        response = http.put('/v4/me/profile', headers=dict(headers(ALICE), **octets),
                            content=json.dumps(dict(version='ME-PROFILE.1', preferred_name=name)).encode())
        assert response.status_code == 200 and response.json() == read_profile()
        return response.json()

    def time_column(conn):
        return conn.execute("SELECT is_nullable,column_default FROM information_schema.columns "
                            "WHERE table_schema='public' AND table_name='cj_traveler_profile' "
                            "AND column_name='updated_at'").fetchone()

    first = get(ALICE)
    assert (first.status_code, first.json()) == (200, wire(None)) and first.headers['cache-control'] == 'no-store'
    assert put(ALICE, None).json() == wire(None)
    assert count('cj_message_scope', alice) == 0 and count('cj_traveler_profile', alice) == 0
    print('PASS never picked: null; a read or a removal creates no row')

    # A profile with any content still needs a time, even if it also has an avatar.
    constraint = 'cj_traveler_profile_content_time_check'
    consent = dict(consented_at='2026-01-01T00:00:00+00:00', consent_text_version='fixture.1')
    with database.connect(alice) as conn:
        conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s)', (alice,))
        for name, birth, help_with, needs, other in (
            ('River', None, [], {}, None),
            (None, '1990-05', [], {}, None),
            (None, None, ['translate'], {}, None),
            (None, None, [], {'vegetarian': consent}, None),
            (None, None, [], {'other': consent}, 'Quiet room'),
        ):
            try:
                with conn.transaction():
                    conn.execute("INSERT INTO cj_traveler_profile(scope,avatar_id,preferred_name,birth_year_month,"
                                 "help_with,needs,needs_other,updated_at) VALUES(%s,'koi',%s,%s,%s,%s::jsonb,%s,NULL)",
                                 (alice, name, birth, help_with, json.dumps(needs), other))
            except psycopg.errors.CheckViolation as error:
                assert error.diag.constraint_name == constraint
            else:
                raise AssertionError('profile content without a timestamp was accepted')
        assert conn.execute("INSERT INTO cj_traveler_profile(scope,preferred_name) VALUES(%s,'River') "
                            "RETURNING updated_at", (alice,)).fetchone()[0] is not None
        conn.rollback()
    print('PASS nonempty profile requires a time; legacy inserts still get the default')

    empty = read_profile()
    assert empty['updated_at'] is None
    for value in ('panda', 'monkey', 'koi', 'crane', 'lantern', 'xiaolongbao', 'train', 'dragon',
                  'rabbit', 'cat', 'yak', 'tiger', 'deer', 'camel', 'swallow', 'teapot'):
        assert (put(ALICE, value).json(), get(ALICE).json()) == (wire(value), wire(value))
        assert read_profile() == empty
    assert count('cj_traveler_profile', alice) == 1
    refused = put(ALICE, 'phoenix')
    assert (refused.status_code, refused.json()) == (400, {'failure': 'invalid'}) and get(ALICE).json() == wire('teapot')
    print('PASS a new account picks and changes; a value outside the list is refused and nothing moves')

    assert put(ALICE, None).json() == wire(None)
    assert read_profile() == empty and save_name(None) == empty
    with owner() as conn:
        assert time_column(conn) == ('YES', 'clock_timestamp()')
        assert conn.execute('SELECT avatar_id,updated_at FROM cj_traveler_profile').fetchall() == [(None, None)]
        expect(lambda: conn.execute(down), 'P0001')
        conn.rollback()
    assert count('cj_traveler_profile', alice) == 1 and read_profile() == empty
    print('PASS avatar-only changes preserve an unset profile time; removing the avatar still blocks down')

    named = save_name('River')
    assert named['preferred_name'] == 'River' and named['updated_at'] is not None
    assert save_name('River') == named
    cleared = save_name(None)
    assert cleared['updated_at'] > named['updated_at']
    assert cleared == dict(empty, updated_at=cleared['updated_at'])
    assert save_name(None) == cleared
    assert put(ALICE, 'teapot').json() == wire('teapot') and read_profile() == cleared
    print('PASS the last field removal advances profile time once; repeat clear and new avatar preserve it')

    profile = http.put('/v4/me/profile', content=b'{"version":"ME-PROFILE.1","preferred_name":"Anna"}',
                       headers=dict(headers(ALICE), **octets))
    assert profile.status_code == 200 and 'avatar_id' not in profile.json()
    assert get(ALICE).json() == wire('teapot')
    assert put(ALICE, None).json() == wire(None)
    kept = http.get('/v4/me/profile', headers=headers(ALICE)).json()
    assert kept == profile.json() and kept['updated_at'] > cleared['updated_at']
    assert kept['preferred_name'] == 'Anna' and count('cj_traveler_profile', alice) == 1
    print('PASS profile and avatar share the row and leave each other alone')

    assert put(ALICE, 'koi').status_code == 200
    assert read_profile() == kept
    with owner() as conn:
        # At this point the only row has a real profile time and an avatar.
        expect(lambda: conn.execute(down), 'P0001')
        conn.rollback()
    assert get(BOB).json() == wire(None)
    assert put(BOB, 'monkey').status_code == 200
    assert (get(ALICE).json(), get(BOB).json()) == (wire('koi'), wire('monkey'))
    assert http.get(PATH).status_code == 401
    assert http.put(PATH, content=body('panda'), headers=octets).status_code == 401
    assert http.get(PATH, headers={'Authorization': 'Bearer nobody'}).status_code == 403
    assert http.put(PATH, content=body('panda'), headers=dict(octets, Authorization='Bearer nobody')).status_code == 403
    assert http.get(PATH + '?scope=' + alice, headers=headers(BOB)).status_code == 400
    assert http.put(PATH, content=body('panda'), headers=headers(ALICE)).status_code == 415
    assert http.put(PATH, content=b' ' * 257, headers=dict(headers(ALICE), **octets)).status_code == 413
    assert get(ALICE).json() == wire('koi')
    print('PASS auth: no token 401, unknown token 403, no cross-account read or write, strict query, type and size')

    with runtime() as conn:
        def bind():
            conn.rollback()
            conn.execute("SELECT set_config('cj.message_scope',%s,false)", (alice,))
        bind()
        assert conn.execute('SELECT avatar_id FROM cj_traveler_profile').fetchall() == [('koi',)]
        assert conn.execute("UPDATE cj_traveler_profile SET avatar_id='panda' WHERE scope=%s", (bob,)).rowcount == 0
        expect(lambda: conn.execute('UPDATE cj_traveler_profile SET updated_at=NULL WHERE scope=%s', (alice,)), '23514')
        for bad in ('phoenix', '', 'KOI'):
            bind()
            expect(lambda: conn.execute('UPDATE cj_traveler_profile SET avatar_id=%s WHERE scope=%s', (bad, alice)), '23514')
        bind()
        expect(lambda: conn.execute('UPDATE cj_traveler_profile SET scope=%s WHERE scope=%s', (bob, alice)), '42501')
        bind()
        expect(lambda: conn.execute('DELETE FROM cj_traveler_profile WHERE scope=%s', (alice,)), '42501')
    print('PASS runtime role: own row only, the table holds the closed list, no new right beyond the column')

    erin_digest, fence_subject = sha256(erin.encode()).hexdigest(), sha256(b'me-avatar-fence').hexdigest()
    with owner() as conn:
        conn.execute("INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
                     "inventory,plan_digest,binding_id,phase) VALUES(%s,'me-avatar-retire','me-avatar-action',%s,%s,"
                     "'[]'::jsonb,%s,'me-avatar','confirmed')",
                     (fence_subject, sha256(b'3378').hexdigest(), b'3378', sha256(b'3378').hexdigest()))
        conn.execute("INSERT INTO cj_account_fence(subject_digest,owner_digest,operation_id,namespace_digests) "
                     "VALUES(%s,%s,'me-avatar-retire',%s::jsonb)", (fence_subject, erin_digest, json.dumps([erin_digest])))
    try:
        AvatarStore(database).write(erin, 'panda')
    except Exception:
        pass
    else:
        raise AssertionError('a retired account stored an avatar')
    assert count('cj_traveler_profile', erin) == 0 and count('cj_message_scope', erin) == 0
    print('PASS retired account: no row')

    with owner() as conn:
        expect(lambda: conn.execute(down), 'P0001')
        conn.rollback()
        assert conn.execute('SELECT count(*) FROM cj_traveler_profile WHERE avatar_id IS NOT NULL').fetchone()[0] == 2
    with owner() as conn:
        conn.execute('DELETE FROM cj_message_scope WHERE scope=%s', (bob,))
    assert count('cj_traveler_profile', bob) == 0
    print('PASS down refuses while an avatar is stored; deleting the message scope removes the row and its avatar')

    with owner() as conn:
        conn.execute('UPDATE cj_traveler_profile SET avatar_id=NULL')
    for isolation in ('REPEATABLE READ', 'SERIALIZABLE'):
        with owner() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL ' + isolation)
            expect(lambda: conn.execute(down), 'P0001')
            conn.rollback()
    with owner() as conn:
        columns = 'SELECT preferred_name,updated_at FROM cj_traveler_profile WHERE scope=%s'
        check = "SELECT convalidated FROM pg_constraint WHERE conrelid='public.cj_traveler_profile'::regclass AND conname=%s"
        before = conn.execute(columns, (alice,)).fetchone()
        assert conn.execute(check, (constraint,)).fetchone() == (True,)
        conn.execute(down)
        assert conn.execute(check, (constraint,)).fetchone() is None
        assert conn.execute(columns, (alice,)).fetchone() == before
        assert time_column(conn) == ('NO', 'clock_timestamp()')
        assert conn.execute("SELECT count(*) FROM information_schema.columns WHERE table_name='cj_traveler_profile' "
                            "AND column_name='avatar_id'").fetchone()[0] == 0
        conn.execute((DIR / '0075_traveler_avatar.sql').read_text())
        assert conn.execute(check, (constraint,)).fetchone() == (True,)
        assert conn.execute(columns, (alice,)).fetchone() == before
        assert time_column(conn) == ('YES', 'clock_timestamp()')
        assert conn.execute("SELECT has_column_privilege('cj_m1_runtime','public.cj_traveler_profile','avatar_id','UPDATE')").fetchone()[0]
        conn.rollback()
    assert read_profile() == kept
    print('PASS down without avatars drops the column, and up adds it back')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
