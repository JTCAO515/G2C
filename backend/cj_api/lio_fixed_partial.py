"""CJ_LIO_FIXED_PARTIAL_SAVE (off by default): an incomplete fixed arrangement no longer stops the itinerary from being saved.

Without it, a planning request whose fixed items are incomplete (or whose later details cannot be bound to one item) answers with a
question and saves nothing. Hong Kong retests of 2026-12-01 (3 of 3 runs): day-by-day sightseeing wishes came back as fixed items and the
whole plan stopped. With the switch on and the account named in CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON, every fixed item is checked on its
own: a complete one stays a locked arrangement exactly as before; an incomplete or unbindable one is NOT put into the saved itinerary
(nothing is invented, nothing is dropped silently) and the answer ends with one fixed question naming it in the traveler's own words.

The list is required (not set, empty or unreadable: off for everybody), the same as the autosave list. The exact value `all`
(#2510, coordinator 12-08: the App still sends LIO-message.2, so real travelers hit this path) turns it on for every signed-in
account. It must be written out: a missing, empty or broken list still means off. A release before this change reads `all` as an
unreadable list (off for everybody, one LIO_FIXED_PARTIAL_SAVE_SUBJECTS_UNREADABLE warning per planning turn; it does not refuse
start-up).
"""
import json
import logging
import os
import re

SWITCH = 'CJ_LIO_FIXED_PARTIAL_SAVE'
SUBJECTS = 'CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON'
EVERYONE = 'all'   # the list's one non-JSON value: every signed-in account (#2510)
MAX_NAMES = 8   # every incomplete item is named; with more than this the plan is not saved partially (nameable() is False)
MAX_NAME_CHARS = 60   # names are shown whole (never cut: a cut could hide a booked arrangement); longer: no partial save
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
    if raw == EVERYONE:
        return True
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
        names.append(name)
    return names


def nameable(descriptions):
    """Partial save names EVERY item it leaves out, each in full; with more than MAX_NAMES of them, or one longer than MAX_NAME_CHARS,
    it is not taken (the old question is asked)."""
    names = _names(descriptions)
    return len(names) <= MAX_NAMES and all(len(name) <= MAX_NAME_CHARS for name in names)


def followup_text(descriptions, locale, *, unmatched=False):
    """The one fixed sentence after a saved itinerary that left some fixed items out. Names are the traveler's own words.

    Every left-out item is named (the caller checks nameable() first). `unmatched` says a fixed declaration in the traveler's words is
    represented by no item at all: a sentence about it follows the named ones, so it is never covered by "no need to reply".
    """
    names = _names(descriptions)
    if not nameable(descriptions):
        raise ValueError('more or longer incomplete fixed items than can be named')
    if locale == 'zh':
        generic = '你提到的固定安排我还没排进去，请告诉我它的名称、日期、时间和地点，补上后我会加进行程并锁定。'
        if not names:
            return '\n\n行程已经保存。' + generic
        listed = '、'.join('「' + name + '」' for name in names)
        text = ('\n\n行程已经保存。' + listed + '我还没把它当作固定安排排进去：如果这是已经约好的，请告诉我具体的时间和地点，'
                '补上后我会加进行程并锁定；如果只是想去，就不用管。')
        return text + ('另外，你还提到了一项已经确定的安排，我也还没排进去，请告诉我它的名称、日期、时间和地点，补上后我会加进行程并锁定。'
                       if unmatched else '')
    generic = ('I have not added the fixed arrangement you mentioned yet: tell me its name, date, time and place and I will add it and '
               'lock it.')
    if not names:
        return '\n\nYour itinerary is saved. ' + generic
    listed = ', '.join('“' + name + '”' for name in names)
    text = ('\n\nYour itinerary is saved. I have not locked ' + listed + ' in as a fixed arrangement yet: if it is already arranged, '
            'tell me the time and place and I will add it and lock it; if it is just something you would like to do, no need to reply.')
    return text + (' You also mentioned an arrangement that is already fixed, which I have not added yet either: tell me its name, date, '
                   'time and place and I will add it and lock it.' if unmatched else '')


def followup_for(descriptions, locale, *, unmatched=False):
    """The follow-up for whatever partial save left out: every item named in full when they can be (nameable), otherwise the
    generic sentence. Never cut, never silent: too many or too long names still say that fixed arrangements were left out."""
    if nameable(descriptions):
        return followup_text(descriptions, locale, unmatched=unmatched)
    return followup_text([], locale, unmatched=True)


def strip_fixed_output(raw):
    """(the intake output with no fixed item, the items taken out) or None when it has none or is not a JSON object."""
    try:
        value = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return None
    if type(value) is not dict or type(value.get('fixed_items')) is not list or not value['fixed_items']:
        return None
    items = list(value['fixed_items'])      # every entry, objects or not: the caller names or mentions each one
    value['fixed_items'] = []
    if type(value.get('unresolved')) is list:   # a fixed-item clarification has nothing left to refer to
        value['unresolved'] = [u for u in value['unresolved'] if not (type(u) is dict and _fixed_field(u.get('field')))]
    return json.dumps(value, ensure_ascii=False), items


def _fixed_field(field):
    return type(field) is str and (field == 'fixed_items' or field.startswith('fixed_items.'))
