"""Data that crosses the harness boundary (docs/design/lio-harness-interfaces.md §3).

Everything here is plain, frozen data: the host (worker adapter, Lab, tests) builds the inputs through the
ports and reads the outputs. The harness itself reads no database and no network; the only environment it reads is
the switch (switch.py).
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

ROLES = ('traveler', 'lio')
# What a write (save a trip, write or delete a memory) can report to the model (#2654, #2656).
WRITE_STATES = ('submitted_unknown', 'done', 'failed', 'stopping')
ORIGINS = ('stated', 'inferred', 'system')
EFFORTS = ('low', 'high', 'max')


@dataclass(frozen=True)
class TurnRequest:
    run_id: str
    account: str  # the account scope; opaque here, state is always read for this account only
    message_id: str
    text: str
    locale: str  # answer language chosen by the host ('zh', 'en', later more)
    today: date  # China calendar day of the question
    entry: str | None = None  # an intent key named by the entry point (a tool page or card action)


@dataclass(frozen=True)
class HistoryTurn:
    role: str  # 'traveler' | 'lio'
    text: str

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError('history role')


@dataclass(frozen=True)
class FileEntry:
    key: str  # e.g. 'nationality', 'diet.allergy'
    text: str
    origin: str = 'stated'  # 'stated' by the traveler | 'inferred' by Lio | 'system'
    safety: bool = False  # allergy, diet, mobility: carried every turn (#2661)

    def __post_init__(self):
        if self.origin not in ORIGINS:
            raise ValueError('entry origin')


@dataclass(frozen=True)
class TravelerFile:
    entries: tuple = ()  # FileEntry


@dataclass(frozen=True)
class TripFile:
    saved: tuple = ()  # lines describing the saved version
    preview: tuple = ()  # lines describing an unsaved preview; never called saved
    version: str | None = None


@dataclass(frozen=True)
class City:
    name: str
    adcode: str


@dataclass(frozen=True)
class WriteStatus:
    kind: str  # 'trip_save' | 'memory_write' | 'memory_delete' | ...
    label: str  # what it is about in the traveler's words; never an internal identifier
    state: str

    def __post_init__(self):
        if self.state not in WRITE_STATES:
            raise ValueError('write state')


@dataclass(frozen=True)
class Stretch:
    """Where this stretch of chat begins and how it was cut (#2645). Metadata only, no traveler text: it is not in any
    of the seven sections and not in the prefix key; turn.py copies `as_trace()` into the trace."""
    start_message_id: str
    started_at: datetime  # timezone-aware; the boundary T handed to the trip snapshot (as_of) and to edit_trip
    turns: int  # earlier turns of this stretch in `history`
    forced: bool = False  # cut at the turn or size limit, not at a gap
    masked: int = 0  # turns changed or dropped by the Memory mask (#2643)
    withheld: bool = False  # the mask could not be decided: no earlier turn was sent at all
    prefix_break: bool | None = None  # ①–⑤a differ from the last turn of this stretch; None when not known

    def __post_init__(self):
        if self.started_at.tzinfo is None or self.started_at.utcoffset() is None:
            raise ValueError('stretch start needs a time zone')

    def as_trace(self):
        return dict(start_message_id=self.start_message_id,
                    started_at=self.started_at.astimezone(timezone.utc).isoformat(), turns=self.turns,
                    forced=self.forced, masked=self.masked, withheld=self.withheld, prefix_break=self.prefix_break)


@dataclass(frozen=True)
class TurnState:
    """What step 1 reads. `traveler`, `trip` and `earlier` are the snapshot taken when this stretch of chat began and
    stay the same for the whole stretch; anything that changed since goes in `updates` and `writes`."""
    traveler: TravelerFile = TravelerFile()
    trip: TripFile | None = None
    earlier: str = ''  # older stretches, summarised by day (#2645)
    history: tuple = ()  # HistoryTurn of this stretch, oldest first, without the current message
    city: City | None = None  # the server-confirmed destination
    updates: tuple = ()  # lines: newly noted about the traveler or the trip during this stretch
    writes: tuple = ()  # WriteStatus
    legacy_planning_open: bool = False  # the old planning dialogue is waiting for an answer
    stretch: Stretch | None = None  # where this stretch begins (#2645); metadata for the trace and edit_trip


@dataclass(frozen=True)
class Source:
    key: str
    title: str
    url: str | None = None
    observed_at: str | None = None


@dataclass(frozen=True)
class FactCard:
    key: str
    kind: str
    text: str
    sources: tuple = ()  # Source


@dataclass(frozen=True)
class Gate:
    risk: str | None = None  # None | 'emergency' | 'decline' (a request Lio turns down with a reviewed sentence)
    keys: tuple = ()  # the safety requirements that matched


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # the model's raw JSON text


@dataclass(frozen=True)
class ToolResult:
    content: str  # what the model reads: JSON text, or an error it can act on
    ok: bool = True
    sources: tuple = ()  # Source


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit_tokens: int | None = None
    cache_miss_tokens: int | None = None


@dataclass(frozen=True)
class ModelRequest:
    system: str
    tools: tuple
    messages: tuple
    effort: str = 'low'
    allow_tools: bool = True
    step: int = 0
    purpose: str = 'answer'  # 'answer' | 'route'


@dataclass(frozen=True)
class ModelTurn:
    text: str = ''
    tool_calls: tuple = ()  # ToolCall
    message: dict | None = None  # the assistant message to send back verbatim (keeps reasoning_content)
    finish: str = 'stop'
    usage: Usage = Usage()

    def assistant_message(self):
        if self.message is not None:
            return self.message
        value = dict(role='assistant', content=self.text)
        if self.tool_calls:
            value['tool_calls'] = [dict(id=call.id, type='function', function=dict(name=call.name, arguments=call.arguments))
                                   for call in self.tool_calls]
        return value


@dataclass(frozen=True)
class Problem:
    code: str
    message: str  # the specific error, written for the model that will retry
    severity: str = 'retry'  # 'retry' | 'block'
    effort: str | None = None  # retry at this level, or 'down' for one level below the failed attempt (#2655)
    quote: str | None = None  # the exact sentence of the draft the problem is about; a trimmable one can be cut out


@dataclass(frozen=True)
class CheckResult:
    key: str
    problems: tuple = ()  # Problem

    @property
    def passed(self):
        return not self.problems


@dataclass(frozen=True)
class Draft:
    text: str = ''
    sources: tuple = ()  # Source, from this turn's tools
    steps: int = 0
    finish: str = 'stop'
    tool_names: tuple = ()  # the tools that really ran, in order
    transcript: tuple = ()  # the tool rounds of this attempt (assistant and tool messages), kept for a retry


@dataclass(frozen=True)
class ShowCard:
    """A card the traveler shows to someone in China (#2655). `zh` is what the other person reads; `gloss` tells the
    traveler, in their language, what the card is for; `original` is the traveler's own message, word for word. Nothing
    else about the traveler goes on a card: it is read by a third party (#2656 share_safe). #2662 draws it."""
    kind: str  # 'ask'
    zh: str
    gloss: str
    original: str = ''


@dataclass(frozen=True)
class Reply:
    text: str
    sources: tuple = ()  # Source
    cards: tuple = ()  # ShowCard; #2662 draws them
    conservative: bool = False


@dataclass(frozen=True)
class TurnResult:
    kind: str  # 'reply' | 'declined'
    reply: Reply | None = None
    reason: str | None = None  # why a declined turn goes back to the old chain
    trace: dict = field(default_factory=dict)

    @property
    def handled(self):
        return self.kind == 'reply'
