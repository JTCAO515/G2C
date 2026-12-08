"""The fixed JT-approved G2C invite cohort for internal plug-ins, and the formal sign-in pool beside it (#2565).

Coordinator 12-08 (#2565): a plug-in roster may hold G2C@01-99 and, besides them, subjects of the formal sign-in pool
(CJ_SIGNIN_POOL_SUBJECTS_JSON in common.env, written by s-signin-pool-roster.py together with the demo roster); every
other check stays as strict as before. Weather, flights and transport have no roster of their own: they take the 99
and the whole pool. Formal accounts share the cohort's counts and allowances (JT 12-08, reminders 137).
"""
from hashlib import sha256
import json
import os
import re

from cj_strict_json import compact

from .configuration import (
    ECB_INTERNAL_SUBJECTS, HOTEL_INTERNAL_SUBJECTS, MENU_INTERNAL_SUBJECTS, METRO_NEARBY_INTERNAL_SUBJECTS,
    NEARBY_INTERNAL_SUBJECTS, ROADBOOK_INTERNAL_SUBJECTS, SIGNIN_POOL_SUBJECTS, TAXI_INTERNAL_SUBJECTS,
    TRANSIT_INTERNAL_SUBJECTS, TRANSLATION_INTERNAL_SUBJECTS)
from .demo_login import SHORT_CODE_SUBJECTS, invitation_subject

# JT already belongs to the 99-account cohort. These are the original C.zh and C.en bindings.
EXTRA_TRANSLATION_SUBJECTS_SHA256 = '842aafcdb577ecfa4f7b70cb5750a62324efbb8e7e835797d1489e12599ba838'
POOL_SUBJECT = re.compile(r'm4-synthetic-demo-[a-z0-9]{12}')
MAX_POOL_SUBJECTS = 256   # the demo roster's own limit (configuration.MAX_DEMO_SUBJECTS)


def generate_plugin_subjects():
    return sorted(invitation_subject(f'G2C@{number:02d}') for number in range(1, 100))


def pool_subjects(raw):
    """The formal sign-in pool subjects; None (key absent) is no pool. Anything but a list of distinct pool-shaped
    subjects, none of them an invitation code's own subject, is refused."""
    if raw is None:
        return frozenset()
    try:
        values = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError('formal_pool_roster_required') from None
    if (type(values) is not list or len(values) > MAX_POOL_SUBJECTS
            or any(type(value) is not str or POOL_SUBJECT.fullmatch(value) is None for value in values)
            or len(set(values)) != len(values) or set(values) & SHORT_CODE_SUBJECTS):
        raise ValueError('formal_pool_roster_required')
    return frozenset(values)


def formal_pool():
    return pool_subjects(os.environ.get(SIGNIN_POOL_SUBJECTS))


def allowed_plugin_subjects(pool):
    """Every subject a plug-in roster may name: G2C@01-99 and the formal pool."""
    return frozenset(generate_plugin_subjects()) | pool


def configured_plugin_subjects(raw, pool=frozenset()):
    try:
        subjects = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError('exact_internal_plugin_roster_required') from None
    expected = frozenset(generate_plugin_subjects())
    if type(subjects) is not list or any(type(subject) is not str for subject in subjects):
        raise ValueError('exact_internal_plugin_roster_required')
    supplied = frozenset(subjects)
    if len(subjects) != len(supplied) or not expected <= supplied or not supplied - expected <= pool:
        raise ValueError('exact_internal_plugin_roster_required')
    return supplied


def configured_translation_subjects(raw, pool=frozenset()):
    try:
        subjects = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError('exact_internal_translation_roster_required') from None
    expected = frozenset(generate_plugin_subjects())
    if type(subjects) is not list or any(type(subject) is not str for subject in subjects):
        raise ValueError('exact_internal_translation_roster_required')
    supplied = frozenset(subjects)
    extra = supplied - expected - pool
    if (len(subjects) != len(supplied) or not expected <= supplied or
            extra and (len(extra) != 2 or
                       sha256(compact(sorted(extra))).hexdigest() != EXTRA_TRANSLATION_SUBJECTS_SHA256)):
        raise ValueError('exact_internal_translation_roster_required')
    return supplied


def configured_subset(raw, pool, refusal):
    """A non-empty roster of distinct subjects, all of them G2C@01-99 or formal pool subjects."""
    try:
        values = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError(refusal) from None
    if type(values) is not list or not values or any(type(item) is not str for item in values):
        raise ValueError(refusal)
    selected = frozenset(values)
    if len(selected) != len(values) or not selected <= allowed_plugin_subjects(pool):
        raise ValueError(refusal)
    return selected


# The plug-in rosters each role reads (s-signin-pool-roster.py `plugins` appends the pool subjects to them).
PLUGIN_ROSTERS = {
    'api': (TAXI_INTERNAL_SUBJECTS, ECB_INTERNAL_SUBJECTS),
    'worker': (TRANSLATION_INTERNAL_SUBJECTS, NEARBY_INTERNAL_SUBJECTS, HOTEL_INTERNAL_SUBJECTS, TRANSIT_INTERNAL_SUBJECTS,
               ROADBOOK_INTERNAL_SUBJECTS, METRO_NEARBY_INTERNAL_SUBJECTS, MENU_INTERNAL_SUBJECTS),
}


def check_plugin_rosters(role, environ=None):
    """{roster: size} for every plug-in roster of `role` present, checked as its plug-in's start-up does, or
    ValueError. s-signin-pool-roster.py runs it in the image on candidate files before it writes them."""
    environ = os.environ if environ is None else environ
    pool = pool_subjects(environ.get(SIGNIN_POOL_SUBJECTS))
    sizes = {}
    for name in PLUGIN_ROSTERS[role]:
        raw = environ.get(name)
        if raw is None:
            continue
        if name == TAXI_INTERNAL_SUBJECTS:
            roster = configured_plugin_subjects(raw, pool)
        elif name == TRANSLATION_INTERNAL_SUBJECTS:
            roster = configured_translation_subjects(raw, pool)
        else:
            roster = configured_subset(raw, pool, 'invalid_plugin_roster')
        sizes[name] = len(roster)
    return sizes


if __name__ == '__main__':
    print(compact(generate_plugin_subjects()).decode('utf-8'))
