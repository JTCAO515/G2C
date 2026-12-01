"""Add the Demo extension period's Meter ledgers to the Demo accounts that already exist.

Meter ledgers are keyed by (scope, unit, period_start, period_end), so extending ``hk_demo`` never
changes an existing ledger: the first Demo period keeps its fixed end (``hk_demo_first_period_end``) and
the extension period gets its own ledger with the same limits. Bootstrap provisions every period for new
accounts; this step does the same for accounts that were bootstrapped before the extension, and only for
accounts that are on the Demo roster and already hold the first Demo period's ledger. It never creates a
ledger for any other account and never rewrites a ledger that exists.
"""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from local_run_context import provision_budget_connection
from cj_api.local_app import ISSUER, scope_for
from cj_api.local_run_context import load_run_context
from cj_run.step_usage import ledger_scope_for
from cj_usage.codec import decode_stored

from .configuration import authorization, beta_subjects, demo_chain


def _periods():
    authorization()
    _, demo = beta_subjects()
    with TemporaryDirectory(prefix='g2c-demo-extension-') as directory:
        path = Path(directory) / 'run.json'
        path.write_text(os.environ['CJ_BETA_RUN_CONTEXT_JSON'])
        original = load_run_context(path, require_active=False)
    _, first, extension = demo_chain(original)
    return sorted(demo), first, extension


def _ledger(db, subject, context, *, lock):
    key = ledger_scope_for(scope_for(ISSUER, subject), context.current.meter)
    row = db.execute('SELECT format_version,ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s'
                     + (' FOR UPDATE' if lock else ''), (key,)).fetchone()
    if row is not None and decode_stored(row[0], row[1]).config != context.current.meter:
        raise ValueError('existing Demo period ledger differs; refusing reset')
    return row


def provision(db):
    """Create the extension period's ledger for each existing Demo account; return (created, existing)."""
    roster, first, extension = _periods()
    created = existing = 0
    for subject in roster:
        if _ledger(db, subject, first, lock=True) is None:
            continue  # never bootstrapped: bootstrap provisions every period itself
        result = provision_budget_connection(db, extension, subject)
        created += result == 'created'
        existing += result == 'existing'
    return created, existing


def verify_applied(db):
    roster, first, extension = _periods()
    for subject in roster:
        if _ledger(db, subject, first, lock=False) is not None and _ledger(db, subject, extension, lock=False) is None:
            raise ValueError('Demo extension period ledger unavailable')
