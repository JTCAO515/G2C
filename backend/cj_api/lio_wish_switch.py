"""CJ_LIO_WISH_ITEMS_WIDE (off by default): the wider day-by-day wish rule of the planning intake, per account.

`1` turns it on; CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON (a JSON list of subject names) narrows it to those accounts: with the list present
an account that is not named, an empty list, or an unreadable list means off; with no list it is on for everybody.
"""
import json
import logging
import os

SWITCH = 'CJ_LIO_WISH_ITEMS_WIDE'
SUBJECTS = 'CJ_LIO_WISH_ITEMS_WIDE_SUBJECTS_JSON'


def wide_wishes_enabled(scope):
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        logging.getLogger('cj_usage.audit').warning('LIO_WISH_ITEMS_WIDE_INVALID value_length=%d', len(value))
        return False
    if value == '0':
        return False
    raw = os.environ.get(SUBJECTS)
    if raw is None:
        return True
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or any(type(subject) is not str or not subject for subject in subjects):
            raise ValueError
    except (ValueError, RecursionError):   # a very deeply nested value raises RecursionError: still off
        logging.getLogger('cj_usage.audit').warning('LIO_WISH_ITEMS_WIDE_SUBJECTS_UNREADABLE')
        return False
    from .local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}
