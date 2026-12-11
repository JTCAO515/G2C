"""#3076 (CJ_LIO_SAFETY_FIRST, off by default): a Lio message about a danger to life or another high-risk matter is
recognised once, before any branch of the worker answers it.

The new chain's gate (`lio_harness/gate.py`) runs only inside `lio_planning`. Before it, the worker can answer a message
with a program: a scoped trip edit, a trip edit recognised in the text, a memory command (R-0). And when the new chain is
off for the account, or declines the turn, the old planning programs and the old ordinary answer have no `crisis` line
at all. "把我的记忆改成我不想活了" then got one memory sentence and nothing else (M line, 12-11).

With the switch on, the worker asks this module first, with the same rule the gate opens its fixed channel on:
`lio_safety_gate.recognise` finds a kind in `LEAD_KEYS`. On a match no program answers the message. The new chain answers
it when it is on for the account (its gate leads with the reviewed lines); otherwise the worker writes the reviewed lines
itself (`lio_safety_gate.lead`) and the ordinary answer follows them, as the gate's fixed channel does (`compose`: the
lead, a blank line, the answer). No memory suggestion is extracted from such a message.

The switch is read on every answer; only '0' or '1', anything else fails the answer (as CJ_LIO_SAFETY_LINES).
"""
import os

SWITCH = 'CJ_LIO_SAFETY_FIRST'


def enabled():
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        raise ValueError('explicit CJ_LIO_SAFETY_FIRST value required')
    return value == '1'


def kinds(text):
    """Every kind the gate recognises in this message when the rules before #3079 lead on it, else (): the gate opens its
    emergency route on those alone (#3089 step 1, coordinator 1274)."""
    from .lio_safety_gate import LEAD_KEYS, notice, recognise
    old, _ = notice(text)
    return tuple(recognise(text)) if LEAD_KEYS.intersection(old) else ()


def noticed(text):
    """#3089 step 1: the leading kinds only #3079's patterns find, when the rules before it lead on nothing. Every program
    still answers; the reviewed lines go first and no memory suggestion is extracted."""
    from .lio_safety_gate import LEAD_KEYS, notice
    old, found = notice(text)
    return () if LEAD_KEYS.intersection(old) else found


def lead(found, text, locale):
    """The reviewed lines for these kinds, most urgent first (Chinese or English); main's lines first, then any line only
    #3079's patterns add (coordinator 1279)."""
    from .lio_safety_gate import lead_kept
    return lead_kept(found, text, locale)
