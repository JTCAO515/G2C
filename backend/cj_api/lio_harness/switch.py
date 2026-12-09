"""The one switch of the new chain (#2657): off unless CJ_LIO_HARNESS is exactly 1 and the account is listed.

Same shape as CJ_LIO_DIALOGUE_HISTORY: CJ_LIO_HARNESS_SUBJECTS_JSON is a JSON list of subjects or exactly `all`.
Any other value is off and leaves an audit code; a mistyped worker.env line never fails an answer.
"""
import json
import logging
import os

SWITCH = 'CJ_LIO_HARNESS'
SUBJECTS = 'CJ_LIO_HARNESS_SUBJECTS_JSON'
EVERYONE = 'all'
_audit = logging.getLogger('cj_usage.audit')


def _scopes(subjects):
    from ..local_app import ISSUER, scope_for
    return {scope_for(ISSUER, subject) for subject in subjects}


def harness_enabled(scope, *, environ=None, scopes=_scopes):
    environ = os.environ if environ is None else environ
    value = environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_HARNESS_INVALID value_length=%d', len(value))
        return False
    if value == '0' or scope is None:
        return False
    raw = environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return False
    if raw == EVERYONE:
        return True
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or len(set(subjects)) != len(subjects) or any(type(s) is not str or not s for s in subjects):
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        _audit.warning('LIO_HARNESS_SUBJECTS_UNREADABLE')
        return False
    return scope in scopes(subjects)
