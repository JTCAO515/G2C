"""Data that crosses the harness boundary (docs/design/lio-harness-interfaces.md §3).

Everything here is plain, frozen data: the host (worker adapter, Lab, tests) builds the inputs through the
ports and reads the outputs. The harness itself reads no database and no network; the only environment it reads is
the switch (switch.py).
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json

ROLES = ('traveler', 'lio')
# What a write (save a trip, write or delete a memory) can report to the model (#2654, #2656).
# proposed: a change was drawn up and waits for the traveler to confirm it; nothing is changed yet (P4 #2644).
WRITE_STATES = ('submitted_unknown', 'done', 'failed', 'stopping', 'proposed')
WRITE_KINDS = ('trip_save', 'memory_write', 'memory_delete')
ORIGINS = ('stated', 'inferred', 'system')
EFFORTS = ('low', 'high', 'max')


@dataclass(frozen=True)
class TurnRequest:
    run_id: str
    account: str  # the account scope; opaque here, state is always read for this account only
    message_id: str
    text: str
    locale: str  # answer language chosen by the host ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko')
    today: date  # China calendar day of the question
    entry: str | None = None  # an intent key named by the entry point (a tool page or card action)
    muted: tuple = ()  # reminder kinds the traveler has turned off (cj_message.lio_muted_reminders, #2852)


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
    reason: str = ''  # why it failed, in the traveler's words (P4's not_saved reasons); never an internal code

    def __post_init__(self):
        if self.state not in WRITE_STATES:
            raise ValueError('write state')


@dataclass(frozen=True)
class WriteAction:
    """One write the program makes for the traveler (#2690): save a trip, write or delete a memory. The model only
    proposes; code builds the action with `write_action` and hands it to the WritePort.

    `key` is the idempotency key: account, message id, kind and `target`, the stable thing written (a trip day, a memory
    entry key) chosen by code. The same message sent again (same account and message_id, as a client does on a weak
    network) makes the same key even if the model words the payload differently the second time; the port keeps one
    write per key, and the first payload stands. `payload` is JSON text with sorted keys. Neither `key`, `target` nor
    `payload` ever reaches the model: what it sees is the WriteStatus line."""
    kind: str  # 'trip_save' | 'memory_write' | 'memory_delete'
    label: str  # the WriteStatus label: the object in the traveler's words
    target: str  # what is written, as code names it: 'trip:2026-12-10', 'memory:diet.allergy'
    payload: str
    key: str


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
    # What this turn's models are told about the traveler's saved preferences (context.MEMORY_LINES). '' when the host has
    # no Memory at all. A key only: the items themselves are a message the host adds to each model call, never state.
    memory: str = ''
    # True when saved items existed and the guard took out every one of them, so the model got none although some are on
    # file (#3326 review P2-1). `memory` stays 'empty' for the model's own note; the allergy card reads this flag and stops.
    memory_filtered: bool = False
    safety_profile: object = None  # safety_profile.Profile of this turn, set by step 1 while CJ_LIO_HARNESS_SAFETY_PROFILE is 1 (M-3);
    # the checks of step 6 read it from here instead of building it again
    # Optional validated MemoryItem tuple used when CJ_LIO_MEMORY_PROSE=on renders MEMORY-RUN-CONSUME@3 prose.
    memory_items: tuple = ()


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
    allergy: bool = False  # with a profile: strip_unsafe takes tasting advice out (safety_gate computes it); unused without
    profile: object = None  # the turn's safety_profile.Profile while CJ_LIO_HARNESS_SAFETY_PROFILE is 1 (M-3), else None
    # A food allergy is really there (said, or an allergy entry or constraint): halal or a mobility limit alone is not.
    # Only strip_vouching reads it (#3326); a gate made by hand keeps the old condition.
    food_allergy: bool = True
    notice: tuple = ()  # #3089 step 1: leading kinds only #3079's patterns find; the route stays, the reviewed lines go first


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
    show: tuple = ()  # cards for the reply that code built from this call's result (make_show_card, #2735)
    # False when the runner answered before it took an operation key (nothing was sent, no registered row): the trace must not
    # number the call (#3427). Not part of what a result is: two results that say the same are equal.
    sent: bool = field(default=True, compare=False)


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
    mode: str = 'enforce'  # 'enforce' | 'observe' (verify.MODES)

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
    evidence: tuple = ()  # what every successful lookup of this turn returned (all attempts): the checks' evidence
    show: tuple = ()  # ShowCard the answer offers to a third party (#2662); checked by share_safe


@dataclass(frozen=True)
class DriverCard:
    """The destination a driver reads (cards.KINDS['driver']). Every value is copied by code from a place lookup."""
    destination_zh: str
    address_zh: str | None = None
    landmark: str | None = None
    pickup_note: str | None = None
    kind: str = 'driver'


@dataclass(frozen=True)
class StepsCard:
    """How to get there, in numbered steps (cards.KINDS['steps']). Every name is copied by code from a route lookup."""
    steps: tuple
    destination_zh: str | None = None
    kind: str = 'steps'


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
class OfferShow:
    """The allergy offer card (#3326, 旅客确认式): the keys of the foods of the nine the traveler seems to be allergic to,
    and nothing else. The App opens its allergy page with them ticked; the card for the staff is made there, from the
    traveler's ticks. Made only by `lio_allergy_offer.offer`; no traveler word and no model word is on it."""
    kind: str  # 'allergy_offer'
    items: tuple  # keys of lio_allergy_offer.KEYS, in that order


@dataclass(frozen=True)
class HelpShow:
    """The local_help card (#2991): the reviewed sentences of a fixed lead word for word, and the numbers they hold.
    Made only by `local_help.show_card`, only for a fixed-lead turn; cards.py checks both against the reviewed lines."""
    kind: str  # 'local_help'
    channels: tuple
    numbers: tuple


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


def pick_localized(base, extra, locale):
    """Pick a string by locale, gated by CJ_I18N_7LANG / CJ_I18N_ENABLED_LOCALES.

    When off (default), keeps the exact binary choice ('zh' if locale == 'zh' else 'en').
    When on, maps to an enabled canonical locale from `base` then `extra`, falling back safely to 'en' (never 'zh').
    """
    from ..i18n_locales import FALLBACK_LOCALE, i18n_7lang_enabled, normalize_locale
    if not i18n_7lang_enabled():
        return base['zh' if locale == 'zh' else FALLBACK_LOCALE]
    code = normalize_locale(locale)
    if code in base:
        return base[code]
    return extra.get(code, base[FALLBACK_LOCALE])


def write_action(request, kind, label, target, payload):
    """The WriteAction for writing `payload` (a JSON-able dict) to `target`, asked for by this message. The key hashes
    the account, the message id, the kind and the target, never the payload: a resent message makes the same key even
    when the payload comes out different, and a different message or target makes a new one."""
    if kind not in WRITE_KINDS:
        raise ValueError('write kind')
    if not target:
        raise ValueError('write target')
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    key = hashlib.sha256(json.dumps([request.account, request.message_id, kind, target], ensure_ascii=False)
                         .encode('utf-8', 'surrogatepass')).hexdigest()
    return WriteAction(kind, label, target, text, key)
