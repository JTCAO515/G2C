"""#2437: a consult question that names a city has that city resolved before the detailed answer.

Without this, a consult the intake marks `needs_tools=false` goes to the answer path before the city is resolved, so
`RealTools.answer` gets no `lio_city` and `visitor_fact` only matches nationwide entries (#1756): the city-level entry
(for example `visitor.beijing.badaling-passport`) is never found.

With CJ_LIO_CONSULT_CITY=1 (worker only; only '0' or '1'; absent = off) such a turn first resolves the named city
(one `tool.lio_city`, the same lookup the tool-consult path already makes). Resolved: the answer gets the confirmed
city. Not resolved, ambiguous, or refused before any request: the turn is answered exactly as before, without a city
question (JT 2026-11-25 B/D: answer first, then ask).
"""
import os

SWITCH = 'CJ_LIO_CONSULT_CITY'


def consult_city_enabled():
    """Server switch; off unless explicitly set to 1. Any other value fails the turn, as the other Lio 0/1 switches."""
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        raise ValueError('explicit consult city switch value required')
    return value == '1'
