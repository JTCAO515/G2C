"""Step 6: checks on the draft before the traveler sees it (#2656 adds the checks; this is the frame).

A check is independent, named, logged in the trace, and can be left out by key to compare with and without it.
It reports problems written for the model that will retry; it never edits the text.
"""
from dataclasses import dataclass
from typing import Callable

from .data import CheckResult, Problem


@dataclass(frozen=True)
class Check:
    key: str
    run: Callable  # (draft, request, state, route, cards) -> iterable of Problem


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
    if draft.finish == 'step_limit':
        return (Problem('step_limit', 'You asked for another lookup on the last step. Answer now from the results you '
                                      'already have and say what they do not cover.'),)
    # DeepSeek: thinking can use up the output allowance and leave no answer text; ask again one level down.
    return (Problem('empty_answer', 'The answer was empty. Write the answer itself.', effort='down'),)


CHECKS = (Check('not_empty', _not_empty),)


def verify(draft, request, state, route, cards=(), *, checks=None, disabled=frozenset()):
    # CHECKS is read at call time, so a test or a Lab run can put a list of its own in place.
    return tuple(CheckResult(check.key, tuple(check.run(draft, request, state, route, cards)))
                 for check in (CHECKS if checks is None else checks) if check.key not in disabled)
