"""Formal sign-in pool accounts keep no Memory (#3019), behind CJ_SIGNIN_POOL_MEMORY_OFF.

The switch lives in Hong Kong's common.env, so the API and the worker read the same value. `off` (the default, also when
the key is absent): nothing here reads the pool roster and every path is byte for byte as before. `on`: an account whose
scope is ``scope_for(ISSUER, subject)`` for a subject of CJ_SIGNIN_POOL_SUBJECTS_JSON (the formal sign-in pool roster
that s-signin-pool-roster.py writes, see deploy/hk/plugin_roster.py) is treated as an account that never granted Memory:

* not read: the worker's Memory capture gives the model the empty envelope through the fence-only path (#2622), and the
  consent answers (`lio_plan_memory.allowed` / `_consent_state`, `LioMemoryExtraction.plan_memory_*`) say not granted;
* not extracted: `LioMemoryExtraction._consented` is False, so nothing is prepared, no model is called, nothing is
  written, and no consent prompt is sent;
* not written: the API refuses a manual save (POST /v2/memories), accepting a Lio suggestion and granting consent.

Reads, pause, withdrawal and erasure are not touched. Invitation-code accounts are never on that roster: unchanged.

Start-up (deploy/hk/configuration.py `signin_pool_memory`, api and worker) refuses a switch value other than off/on
and, with on, a roster that is absent or malformed; `[]` is a valid roster with no pool account. Should the value or the
roster still be unusable when read here (it cannot be after that check), every account is treated as a pool account for
that read (fail closed: an invitation account loses Memory for one turn rather than a pool account gaining it) and one
audit line names the error class only.
"""
from functools import lru_cache
import json
import logging
import os
import re

SWITCH = 'CJ_SIGNIN_POOL_MEMORY_OFF'
ROSTER = 'CJ_SIGNIN_POOL_SUBJECTS_JSON'          # == deploy/hk/configuration.py SIGNIN_POOL_SUBJECTS
POOL_SUBJECT = re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')   # == deploy/hk/plugin_roster.py POOL_SUBJECT
MAX_POOL_SUBJECTS = 256                           # == deploy/hk/plugin_roster.py MAX_POOL_SUBJECTS
_audit = logging.getLogger('cj_usage.audit')


def switch_on():
    """True for exactly `on`, False for `off` or no key; any other value is a ValueError (start-up refuses it)."""
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit CJ_SIGNIN_POOL_MEMORY_OFF value required')
    return value == 'on'


def roster_subjects(raw):
    """The pool subjects of a CJ_SIGNIN_POOL_SUBJECTS_JSON value, or ValueError: absent, not JSON, not a list of at most
    256 distinct pool-shaped subjects. `[]` is no pool account."""
    if raw is None:
        raise ValueError('signin pool roster required')
    try:
        values = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError('signin pool roster required') from None
    if (type(values) is not list or len(values) > MAX_POOL_SUBJECTS
            or any(type(value) is not str or POOL_SUBJECT.fullmatch(value) is None for value in values)
            or len(set(values)) != len(values)):
        raise ValueError('signin pool roster required')
    return frozenset(values)


@lru_cache(maxsize=4)
def _scopes(raw):
    """Parsed once per roster value (the environment does not change after start-up); a failure is not cached."""
    from .local_app import ISSUER, scope_for
    return frozenset(scope_for(ISSUER, subject) for subject in roster_subjects(raw))


def memory_off(scope):
    """True when the account of `scope` must have no Memory: the switch is on and it is a pool account, or the switch or
    the roster cannot be read (fail closed, one audit line). False whenever the switch is off; then nothing is read."""
    if os.environ.get(SWITCH, 'off') == 'off':
        return False
    try:
        if not switch_on():
            return False
        scopes = _scopes(os.environ.get(ROSTER))
    except Exception as error:
        _audit.warning('SIGNIN_POOL_MEMORY_UNREADABLE error=%s mode=no_memory', type(error).__name__)
        return True
    return scope in scopes
