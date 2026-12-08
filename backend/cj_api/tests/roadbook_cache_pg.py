"""#1607 migration 0064 (ROADBOOK.1 public place cache) on a fresh restricted PG (scripts/pg_suites.py roadbook_cache).

Proves the role boundary (cj_m1_runtime SELECT/INSERT only, and only inside an account-bound connection of an
account that is not retired; cj_local_cleanup SELECT/DELETE only under its two purposes; PUBLIC nothing), that
no account data can be stored, PgRoadbookCache through the real LocalDatabase.connect, retention, the pre-rollback
clear and the refusing down. Synthetic values only; only setup and inspection use the cluster owner.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
from cj_api.lio_roadbook import PROMPT_VERSION  # noqa: E402
from cj_api.lio_roadbook_cache import PgRoadbookCache, clear, purge_expired  # noqa: E402
from cj_api.local_app import ISSUER, LocalDatabase, scope_for  # noqa: E402

TABLE = 'cj_roadbook_place_cache'
KEY = f'v{PROMPT_VERSION}:poi:B000A8UIN8'
NAME_KEY = f'v{PROMPT_VERSION}:name:北京:故宫博物院'
CONTENT = dict(poi_id='B000A8UIN8', content=dict(zh=dict(summary='紫禁城。'), en=dict(summary='The Forbidden City.')),
               metro=[dict(name_zh='天安门东站', distance_m=800)], restaurants=[])


def refused(connect, statement, *args, scope=None):
    """True when the statement fails (privilege, policy, trigger or constraint); never commits."""
    with connect() as conn:
        try:
            if scope is not None:
                conn.execute("SELECT set_config('cj.message_scope',%s,true)", (scope,))
            conn.execute(statement, args)
        except psycopg.Error:
            return True
        conn.rollback()
    return False


def bound(connect, scope, statement, *args):
    """Run one statement as `connect`'s role with cj.message_scope set for the transaction; commits."""
    with connect() as conn:
        conn.execute("SELECT set_config('cj.message_scope',%s,true)", (scope,))
        cursor = conn.execute(statement, args)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def main(config, conninfo):
    owner = lambda: psycopg.connect(**config)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
    cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))
    alice, bob = (scope_for(ISSUER, 'm4-synthetic-demo-' + c * 12) for c in 'ab')

    # 1. Grants, RLS and the shape of the table: nothing about an account can be stored.
    with owner() as conn:
        assert conn.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=%s',
                            (TABLE,)).fetchone() == (True, True)
        grants = conn.execute('SELECT grantee,privilege_type FROM information_schema.role_table_grants '
                              "WHERE table_name=%s AND grantee<>current_user ORDER BY 1,2", (TABLE,)).fetchall()
        assert grants == [('cj_local_cleanup', 'DELETE'), ('cj_local_cleanup', 'SELECT'),
                          ('cj_m1_runtime', 'INSERT'), ('cj_m1_runtime', 'SELECT')], grants
        columns = [row[0] for row in conn.execute('SELECT column_name FROM information_schema.columns WHERE table_name=%s '
                                                  'ORDER BY ordinal_position', (TABLE,))]
        assert columns == ['place_key', 'prompt_version', 'content', 'created_at']
        assert conn.execute("SELECT count(*) FROM pg_proc WHERE proname LIKE 'cj_roadbook_%' AND prosecdef").fetchone() == (0,)
    print('PASS grants: cj_m1_runtime SELECT/INSERT, cj_local_cleanup SELECT/DELETE, nobody else; RLS forced; '
          'columns place_key/prompt_version/content/created_at only; no SECURITY DEFINER')

    # 2. The runtime outside an account-bound connection sees and writes nothing.
    with owner() as conn:
        conn.execute(f'INSERT INTO {TABLE}(place_key,prompt_version,content) VALUES (%s,%s,%s)',
                     (NAME_KEY, PROMPT_VERSION, Jsonb(CONTENT)))
    with runtime() as conn:
        assert conn.execute(f'SELECT count(*) FROM {TABLE}').fetchone() == (0,)
    assert refused(runtime, f'INSERT INTO {TABLE}(place_key,prompt_version,content) VALUES (%s,%s,%s)',
                   KEY, PROMPT_VERSION, Jsonb(CONTENT))
    print('PASS without cj.message_scope the runtime reads no row and inserts none')

    # 3. Through the real LocalDatabase.connect and PgRoadbookCache: first write wins, any account reads it.
    database = LocalDatabase(conninfo)
    alice_cache = PgRoadbookCache(database)
    assert alice_cache.get(KEY, scope=alice) is None
    alice_cache.put(KEY, CONTENT, scope=alice)
    alice_cache.put(KEY, dict(CONTENT, poi_id='OTHER'), scope=bob)   # a later write for the same place changes nothing
    assert alice_cache.get(KEY, scope=bob) == CONTENT and alice_cache.get(NAME_KEY, scope=alice) == CONTENT
    print('PASS PgRoadbookCache via LocalDatabase.connect: miss, write, first write wins, shared across accounts')

    # 4. The runtime cannot change or remove a row, set its own time, or store anything but a public place key.
    for statement in (f"UPDATE {TABLE} SET content='{{}}'::jsonb", f'DELETE FROM {TABLE}', f'TRUNCATE {TABLE}'):
        assert refused(runtime, statement, scope=alice), statement
    bound(runtime, alice, f"INSERT INTO {TABLE}(place_key,prompt_version,content,created_at) "
                          "VALUES (%s,%s,%s,'2999-01-01')", f'v{PROMPT_VERSION}:poi:B0FFG1', PROMPT_VERSION, Jsonb(CONTENT))
    with owner() as conn:
        assert conn.execute(f"SELECT created_at < clock_timestamp() + interval '1 minute' FROM {TABLE} WHERE place_key=%s",
                            (f'v{PROMPT_VERSION}:poi:B0FFG1',)).fetchone() == (True,)
    for key, version, content in ((f'v{PROMPT_VERSION}:scope:{alice}', PROMPT_VERSION, CONTENT),   # not a place key
                                  (f'v{PROMPT_VERSION + 1}:poi:B0X', PROMPT_VERSION, CONTENT),     # version mismatch
                                  (f'v{PROMPT_VERSION}:poi:B0Y', PROMPT_VERSION, ['not', 'an', 'object']),
                                  (f'v{PROMPT_VERSION}:poi:B0Z', PROMPT_VERSION, dict(text='x' * 40000))):
        assert refused(runtime, f'INSERT INTO {TABLE}(place_key,prompt_version,content) VALUES (%s,%s,%s)',
                       key, version, Jsonb(content), scope=alice), key
    print('PASS the runtime has no UPDATE/DELETE/TRUNCATE, cannot backdate or postdate a row, and the key, version '
          'and content shape are checked')

    # 5. A retired account (its fence written by account cleanup) reads and writes nothing.
    digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
    with owner() as conn:
        conn.execute("SET session_replication_role=replica")   # the fence's cleanup request is not part of this check
        conn.execute("INSERT INTO cj_account_fence(subject_digest,owner_digest,operation_id,namespace_digests) "
                     "VALUES (%s,%s,'synthetic-operation','[]'::jsonb)", (digest('subject-b'), digest(bob)))
    assert bound(runtime, bob, f'SELECT count(*) FROM {TABLE}') == [(0,)]
    assert refused(runtime, f'INSERT INTO {TABLE}(place_key,prompt_version,content) VALUES (%s,%s,%s)',
                   f'v{PROMPT_VERSION}:poi:B0R', PROMPT_VERSION, Jsonb(CONTENT), scope=bob)
    assert bound(runtime, alice, f'SELECT count(*) FROM {TABLE}') == [(3,)]
    print('PASS a retired account reads and writes no cached place; others still do')

    # 6. Retention: nothing without the purpose, only rows older than 90 days with it; clear removes the rest.
    with cleanup() as conn:
        assert conn.execute(f'SELECT count(*) FROM {TABLE}').fetchone() == (0,)
        assert conn.execute(f'DELETE FROM {TABLE}').rowcount == 0
    with owner() as conn:
        conn.execute(f"UPDATE {TABLE} SET created_at=clock_timestamp()-interval '91 days' WHERE place_key=%s", (NAME_KEY,))
        conn.execute(f"UPDATE {TABLE} SET created_at=clock_timestamp()-interval '89 days' WHERE place_key=%s", (KEY,))
    assert purge_expired(cleanup) == 1
    with owner() as conn:
        assert sorted(row[0] for row in conn.execute(f'SELECT place_key FROM {TABLE}')) == sorted(
            [KEY, f'v{PROMPT_VERSION}:poi:B0FFG1'])
    assert refused(cleanup, f'INSERT INTO {TABLE}(place_key,prompt_version,content) VALUES (%s,%s,%s)',
                   KEY + 'X', PROMPT_VERSION, Jsonb(CONTENT))
    print('PASS retention: cleanup sees nothing without its purpose, deletes only rows older than 90 days, inserts nothing')

    # 7. Down refuses a non-empty cache; after clear it goes down and back up exactly.
    try:
        with psycopg.connect(**config, autocommit=True) as conn:
            migrate.down(conn, migrate.load(), 63)
    except psycopg.Error:
        pass
    else:
        raise AssertionError('0064 down dropped a non-empty place cache')
    assert clear(cleanup) == 2
    with psycopg.connect(**config, autocommit=True) as conn:
        migrate.down(conn, migrate.load(), 63)
        assert conn.execute(f"SELECT to_regclass('public.{TABLE}')").fetchone() == (None,)
        migrate.up(conn, migrate.load(), 64)
        assert conn.execute(f"SELECT to_regclass('public.{TABLE}')").fetchone()[0] is not None
    print('PASS 0064 down refused while places are cached; clear then down/up round trip')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
