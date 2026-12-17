"""Migration 0073: a standard account's MESSAGE scope is storable in cj_trip_ops_proposal.

scripts/pg_suites.py lio_trip_save_host. Builds its own private cluster: at 72 the standard scope is refused by the 0068
CHECK, at 73 it is stored, and the down migration refuses while such a proposal exists. Synthetic data only.
"""
import json
from pathlib import Path
import sys
import tempfile

import psycopg

from cj_api.composition import CompositionUnavailable
from cj_api.lio_harness.ports import perform
from cj_api.local_app import ISSUER, LocalDatabase, scope_for

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lio_trip_save_pg as base  # noqa: E402  (adds scripts/ to sys.path)
import migrate  # noqa: E402
import pg_suites  # noqa: E402

SUBJECT = 'm4-synthetic-demo-s0730'
PREFIX = scope_for(ISSUER, '')
NAME = 'cj_trip_ops_proposal_message_scope_check'


def definition(conn):
    return conn.execute('SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname=%s AND conrelid='
                        "'public.cj_trip_ops_proposal'::regclass", (NAME,)).fetchone()[0]


def stored(conn, value):
    """Whether the CHECK takes this message_scope on the existing row; nothing is kept."""
    with conn.transaction(force_rollback=True):
        conn.execute('ALTER TABLE public.cj_trip_ops_proposal DISABLE TRIGGER USER')
        try:
            with conn.transaction():
                assert conn.execute('UPDATE public.cj_trip_ops_proposal SET message_scope=%s', (value,)).rowcount == 1
        except psycopg.errors.CheckViolation as error:
            assert error.diag.constraint_name == NAME, error.diag.constraint_name
            return False
        return True


def main():
    with tempfile.TemporaryDirectory(prefix='cj0073-', dir='/tmp') as directory:
        root = Path(directory)
        with pg_suites.cluster('trip-scope-0073', port=55899, role='cj_trip_0073_init', root=root/'pg',
                               socket=root/'s') as config:
            migrations = migrate.load()
            latest = migrations[-1]['version']
            with psycopg.connect(**config, autocommit=True) as db:
                migrate.up(db, migrations, 72)
                narrow = definition(db)
            conninfo = root / 'connection.json'
            conninfo.write_text(json.dumps(config))
            port = base.turn(LocalDatabase(conninfo), SUBJECT, True)
            assert port.request.account == PREFIX + SUBJECT and '/' in port.request.account
            action = base.wish(port, '景山')
            try:
                perform(port, action)
            except CompositionUnavailable as failure:
                assert isinstance(failure.__context__, psycopg.errors.CheckViolation)
            else:
                raise AssertionError('0068 accepted a standard MESSAGE scope')
            assert port.journey.store.read_snapshot().proposals == ()
            print('PASS at 72 a standard account proposal is refused by the 0068 CHECK, zero rows')

            with psycopg.connect(**config, autocommit=True) as db:
                migrate.up(db, migrations, 73)
                wide = definition(db)
                assert wide != narrow
            assert perform(port, action).state == 'proposed'
            with psycopg.connect(**config, autocommit=True) as db:
                assert db.execute('SELECT message_scope,status FROM public.cj_trip_ops_proposal').fetchall() == [
                    (port.request.account, 'pending')]
                print('PASS at 73 the same action stores one pending proposal under the unchanged scope')

                longest = PREFIX + 'm4-synthetic-' + 'a' * 80
                assert len(longest) == 125
                for value in (longest, 'a' * 128, 'm-6', 'a/b'):
                    assert stored(db, value), value
                for value in ('', '/leading', ':leading', 'a b', 'a\nb', 'a\tb', 'a\\b', 'a?b', 'a#b', 'a%b', "a'b",
                              'a@b', '账号', 'a' * 129):
                    assert not stored(db, value), repr(value)
                print('PASS only / was added: first character, other characters and the 128 limit are unchanged')

                try:
                    migrate.down(db, migrations, 72)
                except psycopg.Error as error:
                    assert 'trip_ops_message_scope down refused: retained private data' in str(error), str(error)[:300]
                else:
                    raise AssertionError('down ran with a standard account proposal present')
                assert definition(db) == wide
                assert db.execute('SELECT count(*) FROM public.cj_trip_ops_proposal').fetchone() == (1,)
                assert db.execute('SELECT count(*) FROM cj.schema_migrations WHERE version=73').fetchone() == (1,)
                print('PASS down refuses while a row with / exists: constraint, row and ledger untouched')

                with db.transaction():
                    db.execute('ALTER TABLE public.cj_trip_ops_proposal DISABLE TRIGGER USER')
                    db.execute("UPDATE public.cj_trip_ops_proposal SET message_scope='m-6'")
                    db.execute('ALTER TABLE public.cj_trip_ops_proposal ENABLE TRIGGER USER')
                migrate.down(db, migrations, 72)
                assert definition(db) == narrow
                assert db.execute('SELECT count(*) FROM public.cj_trip_ops_proposal').fetchone() == (1,)
                migrate.up(db, migrations, latest)
                assert definition(db) == wide
                print('PASS without such rows down restores the exact 0068 CHECK, keeps the row, and up re-applies')


if __name__ == '__main__':
    main()
