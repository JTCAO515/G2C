"""The new Lio main chain (build 100, #2639): intent table, one system prompt, seven-section context, a bounded tool
loop and checks before the traveler sees the answer. Behind CJ_LIO_HARNESS, default off; the old chain is untouched.

Interfaces, the hook points for #2654–#2657 and what is reused from the old chain:
docs/design/lio-harness-interfaces.md.
"""
VERSION = 'harness.0'

from .ports import Ports  # noqa: E402
from .switch import harness_enabled  # noqa: E402
from .turn import handle_turn  # noqa: E402
from .data import TurnRequest, TurnResult, TurnState  # noqa: E402

__all__ = ['VERSION', 'Ports', 'TurnRequest', 'TurnResult', 'TurnState', 'handle_turn', 'harness_enabled']
