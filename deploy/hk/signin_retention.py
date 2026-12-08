"""Run the formal sign-in retention policy inside the current Hong Kong API container."""

import json
import sys
from tempfile import TemporaryDirectory

import psycopg

from cj_api.composition import CompositionUnavailable
from cj_api.local_app import scope_for
from cj_api.supabase_cleanup import SupabaseCleanupRuntime
from cj_auth.signin_cleanup import purge_expired

from .configuration import Runtime, assembly_cleanup, load_secret_environment, local_database_target


def main() -> int:
    try:
        load_secret_environment('api')
        if not local_database_target():
            raise ValueError('Hong Kong sign-in retention requires the local database')
        with TemporaryDirectory(prefix='g2c-signin-retention-') as root:
            runtime = Runtime.load(root)
            try:
                database = runtime.database()
                cleanup = SupabaseCleanupRuntime(database, assembly_cleanup(database), scope_for)

                def guard(cursor):
                    cursor.execute("SET LOCAL lock_timeout = '3s'")
                    cursor.execute("SET LOCAL statement_timeout = '10s'")
                    cleanup.transaction_guard(cursor)

                challenges, revocations, audit = purge_expired(cleanup.connect, before_transaction=guard)
            finally:
                runtime.close()
    except (OSError, ValueError, KeyError, CompositionUnavailable, psycopg.Error):
        print('ACCOUNT_SIGNIN_RETENTION_FAILED', file=sys.stderr)
        return 1
    print(json.dumps({'challenges_deleted': challenges, 'revocations_deleted': revocations,
                      'staff_audit_deleted': audit}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
