"""Read-only Lio RUN trace views on Hong Kong (#2646), strictly gated by 0070 separate consent (#A01 P0-01).

    python -B -m deploy.hk.lio_trace runs --hours 24
    python -B -m deploy.hk.lio_trace run <run_id> --consent-text-version <ver> [--html /tmp/run.html]
    python -B -m deploy.hk.lio_trace conversation <conversation_id> --consent-text-version <ver> [--html FILE]
    python -B -m deploy.hk.lio_trace export --hours 24 --consent-text-version <ver> > trace.jsonl

Connects as the operator (the cluster superuser, like memory_sensitive_count) and reads inside one
REPEATABLE READ READ ONLY transaction: unexpired, already de-identified cj_lio_turn_trace rows only
(migration 0069), strictly filtered through 0070 `consented_scopes()` (`state='granted'`, exact
`consent_text_version`, `created_at >= changed_at`) with `Stored memory data` stripped. Writes nothing
to the database. --html writes one page inside the container; copy it out with docker cp and delete it afterwards.
"""
import sys


def main(argv=None):
    from cj_trace.view import cli
    from deploy.hk import checkpoint
    from deploy.hk.configuration import load_secret_environment
    load_secret_environment('migrate')
    with checkpoint.operator() as (connection, _):
        return cli(connection, argv)


if __name__ == '__main__':
    sys.exit(main())
