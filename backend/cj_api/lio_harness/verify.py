"""Step 6: checks on the draft before the traveler sees it (#2656 adds the checks; this is the frame).

A check is independent, named, logged in the trace, and can be left out by key to compare with and without it.
It reports problems written for the model that will retry; it never edits the text.

Mode: an `enforce` check's problems are acted on (retry, then a conservative answer, #2655). An `observe` check runs
and is traced the same way, but nothing is done about it: the heuristic ones start there until the regression set
measures how often they stop a good answer (#2647, #2649); moving one to `enforce` is a one-word change and a reviewed PR.
"""
from dataclasses import dataclass, replace
from typing import Callable

from .. import lio_fact_evidence as evidence
from . import checks, safety_checks
from .data import CheckResult, Problem

MODES = ('enforce', 'observe')


@dataclass(frozen=True)
class Check:
    key: str
    run: Callable  # (draft, request, state, route, cards) -> iterable of Problem
    mode: str = 'enforce'

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError('check mode')


def _not_empty(draft, request, state, route, cards):
    """Empty, cut off, refused by the provider's moderation, or stopped at the step limit: no whole answer to show."""
    if draft.finish == 'content_filter':
        # The provider's moderation stopped the answer (#2661): asking again does not help; give the conservative answer.
        return (Problem('content_filter', 'The provider stopped this answer.', 'block'),)
    if draft.text.strip():
        if draft.finish == 'length':
            # The output allowance ran out in the middle of the answer: the traveler would see half a sentence.
            return (Problem('truncated', 'The answer was cut off before it ended. Write it again shorter: the '
                                         'conclusion first, then only the steps the traveler needs.', effort='down'),)
        return ()
    if draft.finish == 'length':
        return (Problem('empty_answer', 'The answer was empty. The output limit was reached. '
                                        'Write a shorter answer with the conclusion first.', effort='down'),)
    if draft.finish == 'bad_arguments':
        return (Problem('bad_format', 'Your last lookup call could not be read: its arguments were not one JSON object, '
                                      'so nothing was looked up. Send it again as a single JSON object with the fields '
                                      'the tool definition lists, or answer from what you have.'),)
    if draft.finish == 'step_limit':
        return (Problem('step_limit', 'You asked for another lookup on the last step. Answer now from the results you '
                                      'already have and say what they do not cover.'),)
    # DeepSeek: thinking can use up the output allowance and leave no answer text; ask again one level down.
    return (Problem('empty_answer', 'The answer was empty. Write the answer itself.', effort='down'),)


def _sourced(draft, request, state, route, cards, *, kinds=None):
    """#2736: keep each tool result intact so a JSON price cannot be confused with a temperature or an id."""
    store = getattr(draft, 'evidence_store', None)
    store_texts = store.texts() if store is not None else ()
    lookups = (*draft.evidence, *store_texts, *(card.text for card in cards),
               *(source.url for source in draft.sources),
               *(source.url for card in cards for source in card.sources))
    found = evidence.index((*lookups, checks._said(request, state)))
    if found.urls:
        # The traveler can supply a time or price, but only a lookup or fact card can vouch for a link.
        found = replace(found, urls=evidence.index(lookups).urls)
    active_kinds = (*evidence.VOLATILE, 'train_flight') if kinds is None else kinds
    missing = {}
    for miss in evidence.unsupported(draft.text, found, kinds=active_kinds):
        # A query parameter such as ?trip_id=... may already be an enforced identifier violation.
        if miss.kind == 'url' and checks.internal_ids(replace(draft, text=miss.written), request, state, route, cards):
            continue
        missing.setdefault(miss.sentence, []).append(miss.written)
    # One quote per sentence, even if several details are unsupported.
    return tuple(Problem('unsourced_fact', f'Missing from the current lookups and fact cards: {", ".join(values)}. '
                         'Leave these details out, or say they need checking.', quote=sentence)
                 for sentence, values in missing.items())


def _sourced_hard(draft, request, state, route, cards):
    """Strict hard-fact sourcing check used when CJ_LIO_HARNESS_SOURCED_ENFORCE=1 (#3588 Milestone B).

    Enforces only hard facts (`money`, `phone`, `url`, `time`, `days`, `train_flight`), avoiding false positives on
    ordinary cultural/travel knowledge or soft percentage observations.
    """
    return _sourced(draft, request, state, route, cards, kinds=evidence.HARD_FACT_KINDS)


CHECKS = (
    Check('not_empty', _not_empty),
    Check('write_claims', checks.write_claims),
    Check('no_internal_ids', checks.internal_ids),
    Check('share_safe', checks.share_safe),
    Check('sourced', _sourced, 'observe'),
    Check('no_absolutes', checks.no_absolutes, 'observe'),
    Check('invented_party', checks.invented_party, 'observe'),
    Check('contract', checks.contract, 'observe'),
    Check('contract_labels', checks.contract_labels, 'observe'),
    Check('lost_passport_steps', safety_checks.lost_passport_steps, 'observe'),
    # S-4b (#2984): recommended items against the traveler's constraints; promoted to enforce when
    # CJ_LIO_HARNESS_SAFETY_ENFORCE=1 (#3587 Milestone A). Defaults stay observe for backward compatibility.
    Check('halal', safety_checks.halal, 'observe'),
    Check('diet_allergy', safety_checks.diet_allergy, 'observe'),
    Check('mobility', safety_checks.mobility, 'observe'),
)
def _kb_official_booking_adr0018(draft, request, state, route, cards):
    from .. import kb_verify
    return kb_verify.verify_official_booking_adr0018(draft, request, state, route, cards)


def _kb_high_risk_redlines(draft, request, state, route, cards):
    from .. import kb_verify
    return kb_verify.verify_high_risk_redlines(draft, request, state, route, cards)


def _kb_cross_city_isolation(draft, request, state, route, cards):
    from .. import kb_verify
    return kb_verify.verify_cross_city_isolation(draft, request, state, route, cards)


SAFETY_ENFORCE_KEYS = frozenset(('diet_allergy', 'halal', 'mobility', 'lost_passport_steps'))
SOURCED_ENFORCE_KEYS = frozenset(('sourced',))
# [Harness-KB-2] (#2969): 3 zero-network deterministic KB verifiers appended ONLY when CJ_LIO_HARNESS_KB_VERIFY=1.
# Kept separate from `CHECKS` so default `CJ_LIO_HARNESS_KB_VERIFY=0` has strictly zero side effects.
KB_CHECKS = (
    Check('kb_official_booking_adr0018', _kb_official_booking_adr0018, 'enforce'),
    Check('kb_high_risk_redlines', _kb_high_risk_redlines, 'enforce'),
    Check('kb_cross_city_isolation', _kb_cross_city_isolation, 'enforce'),
)
KB_VERIFY_KEYS = frozenset(check.key for check in KB_CHECKS)


def effective_checks(*, checks=None, enforce_safety=None, enforce_sourced=None, enforce_kb=None):
    """Return active check list, promoting safety redlines, hard-fact `_sourced`, and/or KB verifiers when gated on."""
    base = CHECKS if checks is None else tuple(checks)
    if enforce_safety is None:
        from .switch import safety_enforce_enabled
        enforce_safety = safety_enforce_enabled()
    if enforce_sourced is None:
        from .switch import sourced_enforce_enabled
        enforce_sourced = sourced_enforce_enabled()
    if enforce_kb is None:
        from .switch import kb_verify_enabled
        enforce_kb = kb_verify_enabled()
    if not enforce_safety and not enforce_sourced and not enforce_kb:
        return base
    out = []
    for check in base:
        if enforce_safety and check.key in SAFETY_ENFORCE_KEYS:
            check = replace(check, mode='enforce')
        if enforce_sourced and check.key in SOURCED_ENFORCE_KEYS:
            run_fn = _sourced_hard if check.run is _sourced else check.run
            check = replace(check, run=run_fn, mode='enforce')
        out.append(check)
    if enforce_kb and checks is None:
        existing_keys = {c.key for c in out}
        for kb_check in KB_CHECKS:
            if kb_check.key not in existing_keys:
                out.append(kb_check)
    return tuple(out)


def verify(draft, request, state, route, cards=(), *, checks=None, disabled=frozenset(),
           enforce_safety=None, enforce_sourced=None, enforce_kb=None):
    # CHECKS is read at call time, so a test or a Lab run can put a list of its own in place.
    active = effective_checks(
        checks=checks, enforce_safety=enforce_safety, enforce_sourced=enforce_sourced, enforce_kb=enforce_kb,
    )
    return tuple(CheckResult(check.key, tuple(check.run(draft, request, state, route, cards)), check.mode)
                 for check in active if check.key not in disabled)


def enforced(results):
    """The problems that are acted on."""
    return [problem for result in results if result.mode == 'enforce' for problem in result.problems]


def trace_entry(result):
    """One check of one attempt in the trace. `mode` is only written for an observing check and `quotes` (the stopped
    sentences; traveler-facing text, private) only when there are some, so an enforced pass reads as before."""
    entry = dict(key=result.key, passed=result.passed, codes=[problem.code for problem in result.problems])
    if result.mode != 'enforce':
        entry['mode'] = result.mode
    quotes = [problem.quote for problem in result.problems if problem.quote]
    if quotes:
        entry['quotes'] = quotes
    return entry
