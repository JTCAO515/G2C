"""R-1b #2666 wiring behind CJ_LIO_MEMORY_MODEL_V3 (worker; only `off` or `on`; absent = off).

On, the existing Lio extraction path only gets narrower:
- before anything is enqueued (and again before the model call), a turn that `sensitive()`, `private_categories()` /
  `_private_signals()` (across raw and folded views, including #3428 traditional Chinese medical terms, companion,
  minor, heights, alcohol and stated diet/mobility needs), or the identifier check hits is skipped, so its words never
  reach `cj_memory_history_job` or the extraction model (ADR-0015 4.2);
- a candidate is evaluated through quote verification, identifier refusal, two-layer privacy checks (word lists plus
  the model's `private` flag) and the conservative label guard (`evaluate_candidate`);
- a candidate is published only when the existing pilot rule accepts it AND the original turn passes
  `turn_may_be_stored` AND every quote takes the label guard's `record` road with no sensitive wording across views
  and no non-False `private` flag.

No new write, no new model call, no wider acceptance. Retry budgeting, cards, and the ADR-0015 columns are later
R-1b/R-1c/R-2a work. Nothing here logs traveller words or which check matched.
"""
import logging
import os

SWITCH = 'CJ_LIO_MEMORY_MODEL_V3'
_audit = logging.getLogger('cj_usage.audit')
_UNSET = object()


def enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        _audit.warning('LIO_MEMORY_MODEL_V3_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def _unique_views(text):
    from .lio_memory_labels import _detection_views
    return _detection_views(text)


def _is_sensitive_any_view(text):
    from .lio_memory_preferences import sensitive
    if type(text) is not str:
        return True
    return any(sensitive(view) for view in _unique_views(text))


def turn_may_be_stored(text):
    """False for a turn that must not be copied into an extraction job or sent to the extraction model.
    Anything that is not text is not stored."""
    from .lio_memory_labels import _private_signals
    from .lio_memory_quote import has_identifier
    if type(text) is not str:
        return False
    return (not _is_sensitive_any_view(text)
            and not _private_signals(text)[1]
            and not has_identifier(text))


def evaluate_candidate(candidate, original, *, confirmed_keep=False, model_private=_UNSET):
    """Run the R-1b guard chain on one candidate: shape, quote verification, identifier refusal,
    two-layer privacy check (`lio_memory_private` across views incl. #3428 + `model_private`), and label guard."""
    from .lio_memory_labels import Verdict, judge
    if type(candidate) is not dict or type(original) is not str:
        return Verdict('drop', 'malformed')
    candidate_flag = candidate['private'] if 'private' in candidate else False
    caller_flag = False if model_private is _UNSET else model_private
    flag = (candidate_flag is not False) or (caller_flag is not False)
    return judge(candidate, original, confirmed_keep=confirmed_keep, model_private=flag)


def records(entry, original, *, model_private=_UNSET):
    """True when every quote of the entry takes the label guard's `record` road against the original turn,
    with no sensitive wording (including folded views and #3428 traditional medical terms) in `entry.text` or any
    quote. Fails closed on malformed entries or a non-False `model_private` / `entry.private`."""
    if type(original) is not str:
        return False
    try:
        text = entry.text
        kind = entry.kind
        raw_evidence = entry.evidence
        if type(raw_evidence) in (str, bytes, bytearray, dict):
            return False
        quotes = tuple(item.quote for item in raw_evidence)
        entry_flag = getattr(entry, 'private') if hasattr(entry, 'private') else False
    except (AttributeError, TypeError):
        return False
    if (not quotes
            or _is_sensitive_any_view(text)
            or any(_is_sensitive_any_view(quote) for quote in quotes)):
        return False
    caller_flag = False if model_private is _UNSET else model_private
    flag = (entry_flag is not False) or (caller_flag is not False)
    return all(
        evaluate_candidate(dict(text=text, quote=quote, kind=kind), original, model_private=flag).route == 'record'
        for quote in quotes)


def allows(entry, original):
    """`supported_preference`, and with the switch on also `turn_may_be_stored(original)` and `records`."""
    from .lio_memory_preferences import supported_preference
    if not supported_preference(entry, original):
        return False
    return not enabled() or (turn_may_be_stored(original) and records(entry, original))
