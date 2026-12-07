"""Read-only count of active memory items about health or religion (#2067, CJ_LIO_MEMORY_GUARD).

With CJ_LIO_MEMORY_GUARD=on such items are no longer given to a model (policy 1.1 §3). This command says how many
there still are, so the guard's effect can be checked without reading anyone's memory: it prints counts only, never
item text, scope, subject or any other account identifier, and it writes nothing.

Run in the operator container with operator.env and common.env, like demo_period_extension (it reads operator.env
itself; nobody handles the connection string):
    python -B -m deploy.hk.memory_sensitive_count

Sensitive items are split by roster. In the roster: internal test accounts (synthetic beta subjects that are not Demo
invitations, plus the internal short-code subjects G2C@NN / CJ_Tester@NN), and Demo invitations (other
m4-synthetic-demo-* subjects, possibly external testers, so counted apart and never used for a smoke). Outside the
roster: every other account, formal sign-in included.
"""
import json

from cj_api.lio_memory_preferences import sensitive
from cj_api.local_app import ISSUER, scope_for
from cj_memory.typed import parse_stored

VERSION = 'G2C-memory-sensitive-count.1'
QUERY = "SELECT scope, original_input FROM cj_memory_item WHERE status = 'active'"
# cj_memory_item has FORCE ROW LEVEL SECURITY with a policy only for cj_m1_runtime, so any other role that is neither a
# superuser nor BYPASSRLS reads zero rows. That would print active=0 and look like "nothing to block"; refuse instead.
SEES_EVERY_SCOPE = 'SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user'


def roster(subjects, demo, short_codes):
    """(internal test scopes, Demo invitation scopes); see the module docstring."""
    tests = frozenset(scope_for(ISSUER, subject) for subject in (set(subjects) - set(demo)) | set(short_codes))
    return tests, frozenset(scope_for(ISSUER, subject) for subject in demo) - tests


def tally(rows, groups):
    """Counts for (scope, original_input) rows; the same health/religion test the guard uses, sensitive()."""
    tests, demo = groups
    result = dict(active=0, sensitive=0, sensitive_internal_test=0, sensitive_demo_invitation=0,
                  sensitive_outside_roster=0, unreadable=0)
    for scope, raw in rows:
        result['active'] += 1
        try:
            text = parse_stored(bytes(raw)).text
        except Exception:  # a row this reader cannot parse is counted, never shown
            result['unreadable'] += 1
            continue
        if sensitive(text):
            result['sensitive'] += 1
            result['sensitive_internal_test' if scope in tests else
                   'sensitive_demo_invitation' if scope in demo else 'sensitive_outside_roster'] += 1
    return result


def read(db, groups):
    """One READ ONLY transaction on an autocommit connection; returns the counts. HK operator role cj is the cluster's
    initdb superuser (deploy/hk/staging.py), so it sees every scope."""
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='30s'")
        if db.execute(SEES_EVERY_SCOPE).fetchone() != (True,):
            raise RuntimeError('memory_count_role_does_not_see_every_scope')
        rows = db.execute(QUERY).fetchall()
    return dict(version=VERSION, **tally(rows, groups))


def main():
    from deploy.hk import checkpoint
    from deploy.hk.configuration import beta_subjects, load_secret_environment
    from deploy.hk.demo_login import SHORT_CODE_SUBJECTS
    load_secret_environment('migrate')
    subjects, demo = beta_subjects()
    groups = roster(subjects, demo, SHORT_CODE_SUBJECTS)
    with checkpoint.operator() as (db, _):
        value = read(db, groups)
    print(json.dumps(value, sort_keys=True))


if __name__ == '__main__':
    main()
