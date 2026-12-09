"""In-memory ports for tests and for lines building on the harness (M-3 to M-6): a scripted model, a tool table and a
fixed state. No network, no database."""
from .ports import Ports
from .data import ModelTurn, ToolCall, ToolResult, TurnState, WriteStatus


class FixedState:
    def __init__(self, state=None):
        self.state = state if state is not None else TurnState()
        self.committed = []

    def load(self, request):
        return self.state

    def commit(self, request, result):
        self.committed.append((request, result))


class ScriptedModel:
    """Answers model calls from a list: a str is a final answer, a ToolCall or tuple of them is a tool round,
    a ModelTurn is used as is. Every request is kept in `requests`."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        if not self.script:
            raise AssertionError('the scripted model was called more often than scripted')
        item = self.script.pop(0)
        if isinstance(item, ModelTurn):
            return item
        if isinstance(item, str):
            return ModelTurn(item)
        return ModelTurn(tool_calls=(item,) if isinstance(item, ToolCall) else tuple(item))


class TableTools:
    """`table` maps a tool name to a ToolResult or to a function (call, request, state) -> ToolResult."""

    def __init__(self, definitions=None, table=None):
        if definitions is None:
            from ..real_services import NATIONAL_TOOLS
            definitions = NATIONAL_TOOLS
        self._definitions = tuple(definitions)
        self.table = dict(table or {})
        self.calls = []

    def definitions(self):
        return self._definitions

    def call(self, call, request, state):
        self.calls.append(call)
        entry = self.table.get(call.name)
        if entry is None:
            return ToolResult('This lookup is not available right now. Answer without it and say what you could not confirm.', ok=False)
        return entry(call, request, state) if callable(entry) else entry


class MemoryWrites:
    """A WritePort in memory. `rows` holds one entry per key. `lose` holds keys whose first answer is lost (the write
    happens, the caller hears `submitted_unknown`); `fail` holds keys whose writes fail until the key is taken out.
    `writes` counts the writes really made."""

    def __init__(self, *, lose=(), fail=()):
        self.rows = {}
        self.lose, self.fail = set(lose), set(fail)
        self.submitted = []
        self.writes = 0

    def _status(self, action, state):
        return WriteStatus(action.kind, action.label, state)

    def submit(self, action):
        self.submitted.append(action.key)
        if self.rows.get(action.key, 'failed') != 'failed':
            return self._status(action, self.rows[action.key])
        # A new key, or one whose earlier write failed and changed nothing: write now.
        self.rows[action.key] = 'failed' if action.key in self.fail else 'done'
        self.writes += self.rows[action.key] == 'done'
        if action.key in self.lose:
            self.lose.discard(action.key)
            return self._status(action, 'submitted_unknown')
        return self._status(action, self.rows[action.key])

    def query(self, action):
        return self._status(action, self.rows.get(action.key, 'failed'))


class ListTrace:
    def __init__(self):
        self.records = []

    def record(self, trace):
        self.records.append(trace)


def ports(script, *, state=None, tools=None, table=None, programs=None, classify=None, memory_intent=None, writes=None,
          shows_cards=True):
    # shows_cards: True here, False on Ports itself. This test host draws ShowCards so the ask card tier stays covered;
    # it says nothing about a real host, which shows cards only once it sets Ports.shows_cards (#2814 review P2-1).
    return Ports(state=FixedState(state), model=ScriptedModel(script), tools=tools or TableTools(table=table),
                 trace=ListTrace(), programs=programs or {}, classify=classify, memory_intent=memory_intent,
                 writes=writes, shows_cards=shows_cards)
