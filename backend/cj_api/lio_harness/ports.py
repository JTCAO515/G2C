"""The four ports a host plugs in (docs/design/lio-harness-interfaces.md §4)."""
from typing import Callable, Mapping, Protocol
from dataclasses import dataclass, field

from .data import ModelRequest, ModelTurn, Reply, ToolCall, ToolResult, TurnRequest, TurnResult, TurnState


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


class TracePort(Protocol):
    def record(self, trace: dict) -> None:
        """One JSON-serialisable record per turn (#2646)."""


Program = Callable[[TurnRequest, TurnState], 'Reply | None']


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
    # The memory line's recogniser (#2660): (request, state) -> 'memory_command' | 'memory_query' | None. It answers
    # with a key only when the whole message is a memory instruction and nothing else. None: no message is one.
    memory_intent: Callable | None = None
