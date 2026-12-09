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
    if draft.text.strip():
        return ()
    if draft.finish == 'step_limit':
        return (Problem('step_limit', 'You asked for another lookup on the last step. Answer now from the results you '
                                      'already have and say what they do not cover.'),)
    # DeepSeek: thinking can use up the output allowance and leave no answer text; ask again one level down.
    return (Problem('empty_answer', 'The answer was empty. Write the answer itself.', effort='low'),)


CHECKS = (Check('not_empty', _not_empty),)


def verify(draft, request, state, route, cards=(), *, checks=CHECKS, disabled=frozenset()):
    return tuple(CheckResult(check.key, tuple(check.run(draft, request, state, route, cards)))
                 for check in checks if check.key not in disabled)
