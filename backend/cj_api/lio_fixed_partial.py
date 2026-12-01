"""CJ_LIO_FIXED_PARTIAL_SAVE (off by default): an incomplete fixed arrangement no longer stops the itinerary from being saved.

Without it, a planning request whose fixed items are incomplete (or whose later details cannot be bound to one item) answers with a
question and saves nothing. Hong Kong retests of 2026-12-01 (3 of 3 runs): day-by-day sightseeing wishes came back as fixed items and the
whole plan stopped. With the switch on and the account named in CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON, every fixed item is checked on its
own: a complete one stays a locked arrangement exactly as before; an incomplete or unbindable one is NOT put into the saved itinerary
(nothing is invented, nothing is dropped silently) and the answer ends with one fixed question naming it in the traveler's own words.

The list is required (not set, empty or unreadable: off for everybody), the same as the autosave list.
"""
import json
import logging
import os
import re

SWITCH = 'CJ_LIO_FIXED_PARTIAL_SAVE'
SUBJECTS = 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON'
MAX_NAMES = 3
MAX_NAME_CHARS = 40
_audit = logging.getLogger('cj_usage.audit')


def partial_save_enabled(scope):
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_FIXED_PARTIAL_SAVE_INVALID value_length=%d', len(value))
        return False
    if value == '0' or scope is None:
        return False
    raw = os.environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return False
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or len(set(subjects)) != len(subjects) or any(type(s) is not str or not s for s in subjects):
            raise ValueError
    except (ValueError, TypeError, RecursionError):   # a very deeply nested value raises RecursionError: still off
        _audit.warning('LIO_FIXED_PARTIAL_SAVE_SUBJECTS_UNREADABLE')
        return False
    from .local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}


def _names(descriptions):
    seen, names = set(), []
    for text in descriptions:
        name = re.sub(r'\s+', ' ', str(text)).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name if len(name) <= MAX_NAME_CHARS else name[:MAX_NAME_CHARS - 1] + '…')
    return names


def followup_text(descriptions, locale, *, unmatched=False):
    """The one fixed sentence after a saved itinerary that left some fixed items out. Names are the traveler's own words."""
    names = _names(descriptions)
    shown, more = names[:MAX_NAMES], len(names) > MAX_NAMES
    if locale == 'zh':
        if shown:
            listed = '、'.join('「' + name + '」' for name in shown) + ('等' if more else '')
            return ('\n\n行程已经保存。' + listed + '我还没把它当作固定安排排进去：如果这是已经约好的，请告诉我具体的时间和地点，'
                    '补上后我会加进行程并锁定；如果只是想去，就不用管。')
        return '\n\n行程已经保存。你提到的固定安排我还没排进去，请告诉我它的名称、日期、时间和地点，补上后我会加进行程并锁定。'
    if shown:
        listed = ', '.join('“' + name + '”' for name in shown) + (' and others' if more else '')
        return ('\n\nYour itinerary is saved. I have not locked ' + listed + ' in as a fixed arrangement yet: if it is already arranged, '
                'tell me the time and place and I will add it and lock it; if it is just something you would like to do, no need to reply.')
    return ('\n\nYour itinerary is saved. I have not added the fixed arrangement you mentioned yet: tell me its name, date, time and '
            'place and I will add it and lock it.')
