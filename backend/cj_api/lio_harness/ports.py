"""The four ports a host plugs in (docs/design/lio-harness-interfaces.md §4)."""
from typing import Callable, Mapping, Protocol
from dataclasses import dataclass, field

from .data import (ModelRequest, ModelTurn, Reply, ToolCall, ToolResult, TurnRequest, TurnResult, TurnState, WriteAction,
                   WriteStatus)


class ToolFailed(Exception):
    """Raised by a ToolPort for a failure the host maps to a message the model can act on (#2655). The tool loop turns it
    into ToolResult(ok=False) and the turn goes on. Anything else a tool raises (metering, authorisation) reaches the
    host unchanged."""


class StatePort(Protocol):
    def load(self, request: TurnRequest) -> TurnState:
        """Everything step 1 reads, for request.account only."""

    def commit(self, request: TurnRequest, result: TurnResult) -> None:
        """Step 8. Called once per handled turn, after the reply is final."""


class ModelPort(Protocol):
    def complete(self, request: ModelRequest) -> ModelTurn:
        """One model call. Raises whatever the host's metering raises; the harness never swallows it."""


class ToolPort(Protocol):
    def definitions(self) -> tuple:
        """The fixed, ordered tool list sent with every call of a conversation."""

    def call(self, call: ToolCall, request: TurnRequest, state: TurnState) -> ToolResult:
        """Run one tool. A failure the model can act on comes back as ToolResult(ok=False) or as ToolFailed."""

    # Optional: `query(call) -> hashable`, what the call asks once the host has normalised it. Two calls with the same
    # query are one lookup (the loop's no-repeat rule). Without it the loop uses `loop.query_of` (argument order only).


class TracePort(Protocol):
    def record(self, trace: dict) -> None:
        """One JSON-serialisable record per turn (#2646)."""


class WritePort(Protocol):
    """Writes made for the traveler (#2690). The host keeps one write per `action.key`."""

    def submit(self, action: WriteAction) -> WriteStatus:
        """Make the write once. A key already seen is not written again and its current status comes back, unless that
        status is `failed` (nothing was changed): then the write is tried again. A timeout or a lost answer comes back
        as `submitted_unknown`, never as an exception."""

    def query(self, action: WriteAction) -> WriteStatus:
        """The status of the write made for this action, without writing anything."""


def perform(port, action):
    """Submit once; when the result is not known, ask about the same action instead of submitting again. The status
    that comes back is what the traveler may be told (as a status line), and only that."""
    status = port.submit(action)
    return port.query(action) if status.state == 'submitted_unknown' else status


Program = Callable[[TurnRequest, TurnState], 'Reply | None']
UNSET_PROSE = object()


@dataclass(frozen=True)
class Ports:
    state: StatePort
    model: ModelPort
    tools: ToolPort
    trace: TracePort | None = None
    # Code that answers an intent of channel 'program' by itself (memory commands: #2660). Missing or None: declined.
    programs: Mapping[str, Program] = field(default_factory=dict)
    # One light model call for a message no rule recognised; None keeps it on the general path (#2652).
    classify: Callable | None = None
    # Opt-in: also call `classify` on ambiguous multi-row rule ties that collapsed to GENERAL (#3587 Milestone A).
    classify_ambiguous: bool = False
    # The memory line's recogniser (#2660): (request, state) -> 'memory_command' | 'memory_query' | None. It answers
    # with a key only when the whole message is a memory instruction and nothing else. None: no message is one.
    memory_intent: Callable | None = None
    # Writes for the traveler (#2690). None until the trip object (#2644) and memory (#2659) lines wire theirs.
    writes: WritePort | None = None
    # The host can show a ShowCard (`Reply.cards`) to the traveler (#2814 review P2-1). False: the conservative answer
    # never offers the ask card tier. The worker host sets it (#2836): it writes the cards as `lio_show:` and the
    # timeline serves them as `rich.show` (LIO-answer-rich.2). The ask tier's text never points at the card
    # (failure.ASK_LEAD), so it still reads right on an App that declares only rich.1 and shows no card.
    shows_cards: bool = False
    # (request, state, gate) -> may this trip_plan message be answered with edit_trip (#2644). None: none is.
    trip_edit: Callable | None = None
    # Host pre-resolved MEMORY-RUN-CONSUME@3 MemoryProse (or None when off/unaligned); UNSET_PROSE lets handle_turn resolve once.
    memory_prose: object = UNSET_PROSE
    # Optional AG-UI style progress event callback (#3588 Milestone B): receives `streaming.StreamEvent`.
    emit_event: Callable | None = None
    # v3 cross-review: place mutable TripFile snapshot in dynamic Zone-4 (section ⑥) instead of Zone-2 prefix.
    trip_in_dynamic_tail: bool = False
    # v3 cross-review: optional memory scope epoch bound into context.prefix_key() for erasure/withdrawal invalidation.
    scope_epoch: int | None = None
    # Build 109 Phase 3-B (#2969, Spec §6.2): explicit per-turn v4 no-legacy-fallback flag propagated from host to handle_turn.
    v4_no_legacy_fallback: bool | None = None
