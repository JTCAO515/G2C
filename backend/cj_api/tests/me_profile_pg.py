"""ME-PROFILE.1 (build 101, #1883) on a fresh restricted PG: scripts/pg_suites.py me_profile.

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
import migrate  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, scope_for  # noqa: E402
from cj_api.local_worker_context import checker_for  # noqa: E402
from cj_api.me_profile import ProfileStore, register_me_profile_routes  # noqa: E402
from cj_message.auth_boundary import Boundary  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PATH = '/v4/me/profile'
V = 'me-needs-consent.1'
ALICE, BOB, ERIN = ('m4-synthetic-demo-' + c * 12 for c in 'abe')


def expect(fn, *states):
    try:
        fn()
    except psycopg.Error as error:
        assert error.sqlstate in states, (states, error.sqlstate, str(error)[:200])
        return
    raise AssertionError('statement was allowed')


def main(config, conninfo):
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT max(version) FROM cj.schema_migrations').fetchone()[0] >= 72
    owner = lambda: psycopg.connect(**config)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
    alice, bob, erin = (scope_for(ISSUER, s) for s in (ALICE, BOB, ERIN))
    database = LocalDatabase(conninfo)

    def rows(scope):
        with owner() as conn:
            return conn.execute('SELECT count(*) FROM cj_traveler_profile WHERE scope=%s', (scope,)).fetchone()[0]

    def scope_rows(scope):
        with owner() as conn:
            return conn.execute('SELECT count(*) FROM cj_message_scope WHERE scope=%s', (scope,)).fetchone()[0]

    scratch = tempfile.mkdtemp(prefix='cj1883-')
    atexit.register(shutil.rmtree, scratch, True)
    auth = Path(scratch) / 'auth'
    dev_auth.init(auth, [ALICE, BOB])
    boundary = Boundary(checker_for(auth), lambda p: database.message_repository(scope_for(p.issuer, p.subject)),
                        lambda: 'unused')

    # --- off: the routes do not exist ----------------------------------------------------------------------------------
    os.environ.pop('CJ_ME_PROFILE', None)
    closed = FastAPI()
    register_me_profile_routes(closed, boundary, database)
    bearer = {'Authorization': 'Bearer ' + dev_auth.token(auth, ALICE, 30)}
    assert TestClient(closed).get(PATH, headers=bearer).status_code == 404
    assert TestClient(closed).put(PATH, content=b'{}', headers=bearer).status_code == 404
    print('PASS switch off: GET and PUT are 404')

    os.environ['CJ_ME_PROFILE'] = 'on'
    os.environ.pop('CJ_ME_PROFILE_MIN_AGE', None)
    app = FastAPI()
    register_me_profile_routes(app, boundary, database)
    http = TestClient(app)

    def headers(subject):
        return {'Authorization': 'Bearer ' + dev_auth.token(auth, subject, 30)}

    def get(subject):
        return http.get(PATH, headers=headers(subject))

    def put(who, /, **fields):
        return http.put(PATH, content=json.dumps(dict(version='ME-PROFILE.1', **fields)).encode(),
                        headers=dict(headers(who), **{'Content-Type': 'application/octet-stream'}))

    # --- an account that never wrote: empty, and reading provisions nothing -----------------------------------------
    first = get(ALICE)
    assert first.status_code == 200 and first.headers['cache-control'] == 'no-store'
    assert first.json() == dict(version='ME-PROFILE.1', preferred_name=None, birth_year_month=None, help_with=[], needs=[],
                                needs_other=None, updated_at=None, min_age=18)
    assert scope_rows(alice) == 0 and rows(alice) == 0
    print('PASS never written: empty profile; a read creates no row')

    # --- under age: 422 and nothing at all is stored, not even the other fields of the same request -------------------
    young = put(ALICE, preferred_name='Anna', birth_year_month='2020-01')
    assert (young.status_code, young.json()) == (422, {'failure': 'under_min_age', 'min_age': 18})
    assert rows(alice) == 0 and scope_rows(alice) == 0
    print('PASS under the minimum age: 422 and no field or row is written')

    # --- a need without consent: nothing is stored -----------------------------------------------------------------------------
    refused = put(ALICE, preferred_name='Anna', needs=['halal'])
    assert (refused.status_code, refused.json()) == (400, {'failure': 'consent_required'})
    assert rows(alice) == 0
    print('PASS a new need without consent_text_version: 400 and nothing is written')

    # --- a brand-new account writes its first profile; partial updates; per-need consent ------------------------------
    made = put(ALICE, preferred_name='Anna', birth_year_month='1994-07')
    assert made.status_code == 200, made.text
    assert (made.json()['preferred_name'], made.json()['birth_year_month'], made.json()['needs']) == ('Anna', '1994-07', [])
    assert scope_rows(alice) == 1 and rows(alice) == 1
    repeat = put(ALICE, preferred_name='Anna', birth_year_month='1994-07')
    assert repeat.json() == made.json()                                  # same values: updated_at does not move
    halal = put(ALICE, help_with=['food', 'plan_trip'], needs=['halal'], consent_text_version=V).json()
    assert halal['help_with'] == ['plan_trip', 'food'] and halal['preferred_name'] == 'Anna'
    stamp = halal['needs'][0]['consented_at']
    assert halal['needs'] == [dict(code='halal', consented_at=stamp, consent_text_version=V)]
    more = put(ALICE, needs=['halal', 'other'], needs_other='Ground floor rooms', consent_text_version='v2').json()
    assert more['needs'][0] == halal['needs'][0]
    assert more['needs'][1]['code'] == 'other' and more['needs'][1]['consent_text_version'] == 'v2'
    assert more['needs_other'] == 'Ground floor rooms'
    assert put(ALICE, needs_other='Near a lift').json() == {'failure': 'consent_required'}
    assert get(ALICE).json() == more                                     # the refused change left everything as it was
    less = put(ALICE, needs=['halal']).json()
    assert less['needs'] == halal['needs'] and less['needs_other'] is None
    none = put(ALICE, needs=[], birth_year_month=None).json()
    assert none['needs'] == [] and none['birth_year_month'] is None and none['preferred_name'] == 'Anna'
    with owner() as conn:
        assert conn.execute('SELECT needs FROM cj_traveler_profile WHERE scope=%s', (alice,)).fetchone()[0] == {}
    print('PASS own profile: partial update, idempotent repeat, per-need consent time and version, removal deletes both')

    # --- authorisation negatives ----------------------------------------------------------------------------------------------------
    assert get(BOB).json()['preferred_name'] is None                     # bob never sees alice's row
    assert put(BOB, preferred_name='Bob').status_code == 200
    assert get(ALICE).json()['preferred_name'] == 'Anna' and get(BOB).json()['preferred_name'] == 'Bob'
    for extra in ({'scope': alice}, {'subject': ALICE}, {'account': ALICE}):      # no field can name another account
        assert put(BOB, preferred_name='Mallory', **extra).status_code == 400
    octets = {'Content-Type': 'application/octet-stream'}
    payload = b'{"version":"ME-PROFILE.1","preferred_name":"Mallory"}'
    assert http.get(PATH).status_code == 401
    assert http.put(PATH, content=payload, headers=octets).status_code == 401
    assert http.get(PATH, headers={'Authorization': 'Bearer nobody'}).status_code == 403
    assert http.put(PATH, content=payload, headers=dict(octets, Authorization='Bearer nobody')).status_code == 403
    assert http.get(PATH + '?scope=' + alice, headers=headers(BOB)).status_code == 400
    assert http.put(PATH + '?x=1', content=payload, headers=dict(headers(ALICE), **octets)).status_code == 400
    assert http.put(PATH, content=payload, headers=headers(ALICE)).status_code == 415
    assert http.put(PATH, content=b' ' * 4097, headers=dict(headers(ALICE), **octets)).status_code == 413
    assert http.put(PATH, content=b'not json', headers=dict(headers(ALICE), **octets)).json() == {'failure': 'invalid'}
    assert get(ALICE).json()['preferred_name'] == 'Anna'
    print('PASS auth: no token 401, unknown token 403, no cross-account read or write, strict query, type and size')

    # --- the runtime role: own row only, no delete, consent shape enforced by the table -------------------------------
    with runtime() as conn:
        def bind():
            conn.rollback()
            conn.execute("SELECT set_config('cj.message_scope',%s,false)", (alice,))
        bind()
        assert conn.execute('SELECT count(*) FROM cj_traveler_profile').fetchone()[0] == 1
        assert conn.execute("UPDATE cj_traveler_profile SET preferred_name='x' WHERE scope=%s", (bob,)).rowcount == 0
        bind()
        expect(lambda: conn.execute('DELETE FROM cj_traveler_profile WHERE scope=%s', (alice,)), '42501')
        bind()
        expect(lambda: conn.execute('UPDATE cj_traveler_profile SET scope=%s WHERE scope=%s', (bob, alice)), '42501')
        bind()
        expect(lambda: conn.execute('TRUNCATE cj_traveler_profile'), '42501')
        for bad in ('{"halal":{}}', '{"halal":true}', '{"halal":{"consented_at":"t"}}', '{"halal":[]}',
                    '{"halal":[{"consented_at":"t","consent_text_version":"v"}]}', '{"halal":null}',
                    '{"halal":{"consented_at":null,"consent_text_version":null}}',
                    '{"halal":{"consented_at":"t","consent_text_version":null}}',
                    '{"halal":{"consent_text_version":"v"}}',
                    '{"diabetes":{"consented_at":"t","consent_text_version":"v"}}', '[]'):
            bind()
            expect(lambda: conn.execute('UPDATE cj_traveler_profile SET needs=%s::jsonb WHERE scope=%s', (bad, alice)), '23514')
        bind()
        expect(lambda: conn.execute("UPDATE cj_traveler_profile SET needs_other='x' WHERE scope=%s", (alice,)), '23514')
    print('PASS runtime role: own row only, no delete or truncate; a need cannot be stored without its consent record')

    # --- a retired account creates nothing -------------------------------------------------------------------------------------------
    erin_digest, fence_subject = sha256(erin.encode()).hexdigest(), sha256(b'me-profile-fence').hexdigest()
    with owner() as conn:
        conn.execute("INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,"
                     "inventory,plan_digest,binding_id,phase) VALUES(%s,'me-profile-retire','me-profile-action',%s,%s,"
                     "'[]'::jsonb,%s,'me-profile','confirmed')",
                     (fence_subject, sha256(b'1883').hexdigest(), b'1883', sha256(b'1883').hexdigest()))
        conn.execute("INSERT INTO cj_account_fence(subject_digest,owner_digest,operation_id,namespace_digests) "
                     "VALUES(%s,%s,'me-profile-retire',%s::jsonb)", (fence_subject, erin_digest, json.dumps([erin_digest])))
    try:
        ProfileStore(database).write(erin, {'preferred_name': 'Erin'}, None)
    except Exception:
        pass
    else:
        raise AssertionError('a retired account wrote a profile')
    assert rows(erin) == 0 and scope_rows(erin) == 0
    print('PASS retired account: no profile row and no scope row')

    # --- erasure and down ----------------------------------------------------------------------------------------------------
    with owner() as conn:
        assert {r[0] for r in conn.execute("SELECT confdeltype FROM pg_constraint WHERE conrelid='cj_traveler_profile'::regclass AND contype='f'")} == {'c'}
        conn.execute('DELETE FROM cj_message_scope WHERE scope=%s', (alice,))
    assert rows(alice) == 0 and rows(bob) == 1
    print('PASS erasure: the profile cascades away with the account\'s message scope; other accounts keep theirs')
    with owner() as conn:
        conn.autocommit = True
        migrations = migrate.load()
        latest = migrations[-1]['version']
        try:
            migrate.down(conn, migrations, 71)
        except psycopg.Error as error:
            assert 'retained private data' in str(error)
        else:
            raise AssertionError('down ran with a profile present')
        conn.execute('DELETE FROM cj_message_scope WHERE scope=%s', (bob,))
        migrate.down(conn, migrations, 71)
        assert conn.execute("SELECT to_regclass('public.cj_traveler_profile')").fetchone()[0] is None
        migrate.up(conn, migrations, latest)
        assert conn.execute("SELECT to_regclass('public.cj_traveler_profile')").fetchone()[0] is not None
    print('PASS down refused while a profile exists; after it is gone it drops the table and up re-applies')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
