"""Read-only staff projection and formal sign-in allowlist preparation."""

import argparse
import json
import os
from pathlib import Path
import sys

import psycopg

from cj_auth.beta_roster import (
    MAX_BATCH_BYTES,
    SNAPSHOT_VERSION,
    BetaSnapshot,
    BetaUser,
    EnrollmentBatch,
    prepare_allowlist,
)
from cj_strict_json import reject_duplicates

from . import checkpoint
from .configuration import authorization, decoded, load_secret_environment, local_database_target
from .formal_signin import ALLOWLIST_ENV, IDENTITY_KEY_ENV


def read_snapshot(connection) -> BetaSnapshot:
    captured_at, = connection.execute('SELECT transaction_timestamp()').fetchone()
    rows = connection.execute("""
        SELECT split_part(p.scope, ':', 4), p.state, p.bound_at, max(i.last_signin_at),
               coalesce(array_agg(i.provider ORDER BY i.provider)
                   FILTER (WHERE i.provider IS NOT NULL), ARRAY[]::text[])
        FROM public.cj_signin_pool p
        LEFT JOIN public.cj_signin_identity i ON i.scope = p.scope
        GROUP BY p.scope
        ORDER BY p.scope
        LIMIT 257
    """).fetchall()
    return BetaSnapshot(
        version=SNAPSHOT_VERSION,
        captured_at=captured_at,
        users=tuple(BetaUser(subject=subject, state=state, bound_at=bound_at,
                             last_signin_at=last_signin, providers=providers)
                    for subject, state, bound_at, last_signin, providers in rows),
    )


def export_snapshot() -> BetaSnapshot:
    load_secret_environment('migrate')
    with checkpoint.operator() as (connection, _), connection.transaction(), connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cursor.execute("SET LOCAL lock_timeout = '3s'")
        cursor.execute("SET LOCAL statement_timeout = '10s'")
        checkpoint.runtime_transaction(cursor, Path(os.environ['CJ_DEPLOY_CONTROL']))
        return read_snapshot(connection)


def enrollment_configuration() -> list[str]:
    load_secret_environment('worker')
    authorization()
    current = json.loads(os.environ.get(ALLOWLIST_ENV, '[]'),
                         object_pairs_hook=reject_duplicates(ValueError, 'duplicate allowlist field'))
    if not isinstance(current, list):
        raise ValueError('invalid existing sign-in allowlist')
    raw = sys.stdin.buffer.read(MAX_BATCH_BYTES + 1)
    if len(raw) > MAX_BATCH_BYTES:
        raise ValueError('beta enrollment batch too large')
    batch = EnrollmentBatch.model_validate(
        json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate enrollment field')),
    )
    return prepare_allowlist(decoded(IDENTITY_KEY_ENV), current, batch)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('export-snapshot', 'prepare-allowlist'))
    command = parser.parse_args().operation
    try:
        if not local_database_target():
            raise ValueError('Hong Kong database required')
        output = (export_snapshot().model_dump_json() if command == 'export-snapshot'
                  else json.dumps(enrollment_configuration(), separators=(',', ':')))
    except (OSError, ValueError, KeyError, psycopg.Error):
        print('BETA_USERS_OPERATION_REFUSED', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
