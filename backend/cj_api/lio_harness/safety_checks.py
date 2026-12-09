"""Step 6 checks that hold the answer to the safety rules (#2661). The rules live in cj_api.lio_safety_gate, as the
gate's do: this package holds no regular expressions for the traveler's message.
"""
from .data import Problem


def lost_passport_steps(draft, request, state, route, cards):
    """A question about a lost passport that the gate gives no reviewed lead for ("如果护照丢了怎么办"): the answer still
    says to report it to the police and to go to the embassy or consulate."""
    from ..lio_safety_gate import answer_lacks
    lines = answer_lacks(request.text, draft.text)
    if not lines:
        return ()
    return (Problem('lost_passport_steps', 'The traveler asks what to do about a lost passport. The answer must also '
                                           'say these steps, in its own words: ' + ' '.join(lines)),)
