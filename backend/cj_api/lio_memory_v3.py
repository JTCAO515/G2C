"""R-1b #2666 wiring behind CJ_LIO_MEMORY_MODEL_V3 (worker; only `off` or `on`; absent = off).

On, the existing Lio extraction path only gets narrower:
- before anything is enqueued, a turn that `sensitive()` or the identifier check hits is skipped, so its words never
  reach `cj_memory_history_job` (ADR-0015 4.2);
- a candidate is published only when the existing pilot rule accepts it AND the label guard would record it as a
  general statement: every quote is really in the turn, no id/phone/card number, nothing private, nothing relayed
  from someone else.

No new write, no new model call, no wider acceptance. The model call, the retry, the cards and the ADR-0015 columns are
later R-1b/R-1c/R-2a work. Nothing here logs traveller words or which check matched.
"""
import logging
import os

SWITCH = 'CJ_LIO_MEMORY_MODEL_V3'
_audit = logging.getLogger('cj_usage.audit')


def enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        _audit.warning('LIO_MEMORY_MODEL_V3_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def turn_may_be_stored(text):
    """False for a turn that must not be copied into an extraction job. Anything that is not text is not stored."""
    from .lio_memory_preferences import sensitive
    from .lio_memory_quote import has_identifier
    return type(text) is str and not sensitive(text) and not has_identifier(text)


def records(entry, original):
    """True when every quote of the entry takes the label guard's `record` road against the original turn."""
    from .lio_memory_labels import judge
    evidence = tuple(entry.evidence)
    return bool(evidence) and all(
        judge(dict(text=entry.text, quote=item.quote, kind=entry.kind), original, model_private=False).route == 'record'
        for item in evidence)


def allows(entry, original):
    """`supported_preference`, and with the switch on also `records`."""
    from .lio_memory_preferences import supported_preference
    if not supported_preference(entry, original):
        return False
    return not enabled() or records(entry, original)
