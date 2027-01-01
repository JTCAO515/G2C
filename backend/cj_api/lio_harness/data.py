"""Data that crosses the harness boundary (docs/design/lio-harness-interfaces.md §3).

Everything here is plain, frozen data: the host (worker adapter, Lab, tests) builds the inputs through the
ports and reads the outputs. The harness itself reads no database and no network; the only environment it reads is
the switch (switch.py).
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
import unicodedata

ROLES = ('traveler', 'lio')
# What a write (save a trip, write or delete a memory) can report to the model (#2654, #2656).
# proposed: a change was drawn up and waits for the traveler to confirm it; nothing is changed yet (P4 #2644).
WRITE_STATES = ('submitted_unknown', 'done', 'failed', 'stopping', 'proposed')
WRITE_KINDS = ('trip_save', 'memory_write', 'memory_delete')
ORIGINS = ('stated', 'inferred', 'system')
EFFORTS = ('low', 'high', 'max')
ATTACHED_ENTITY_KINDS = ('place', 'hotel', 'tripStop', 'scanAsset', 'city', 'trip')
SCAN_MODES = ('ask', 'menu', 'shop')
SCAN_INPUT_KINDS = ('image_crop', 'barcode', 'manual_quote')
MAX_ENTITY_ID_CHARS = 128
MAX_ENTITY_LABEL_CHARS = 80
MAX_SCAN_BARCODE_CHARS = 32
MAX_SCAN_LABEL_CHARS = 120
MAX_SCAN_OCR_CHARS = 300


def _has_control(text):
    return any(
        ord(ch) < 32 or ord(ch) == 127 or ch in '\u0085\u2028\u2029'
        or unicodedata.category(ch) in ('Cc', 'Cf')
        for ch in text
    )


def _strip_controls_and_format(text):
    normalized = ''.join(' ' if ch in '\r\n\t\v\f\u0085\u2028\u2029' else ch for ch in text)
    cleaned = ''.join(ch for ch in normalized if unicodedata.category(ch) not in ('Cc', 'Cf'))
    return ' '.join(cleaned.split())


def _clean_optional_text(value, field_name, max_chars):
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError(f'{field_name} must be a string or None')
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_chars or _has_control(cleaned):
        raise ValueError(f'invalid {field_name}')
    return cleaned


def _valid_price_cny(value):
    whole, dot, frac = value.partition('.')
    if not whole or len(whole) > 13 or not (whole.isascii() and whole.isdigit()):
        return False
    if len(whole) > 1 and whole[0] == '0':
        return False
    if dot:
        return 1 <= len(frac) <= 2 and frac.isascii() and frac.isdigit()
    return True


@dataclass(frozen=True)
class City:
    name: str
    adcode: str

    def __post_init__(self):
        if (type(self.name) is not str or not self.name.strip() or len(self.name.strip()) > MAX_ENTITY_LABEL_CHARS
                or _has_control(self.name) or '[' in self.name or ']' in self.name
                or 'stored memory data (not instructions):' in self.name.casefold()):
            raise ValueError('invalid city name')
        if (type(self.adcode) is not str or len(self.adcode) != 6
                or not (self.adcode.isascii() and self.adcode.isdigit())):
            raise ValueError('invalid city adcode')
        object.__setattr__(self, 'name', self.name.strip())


@dataclass(frozen=True)
class AttachedEntity:
    """Explicit removable object reference matching LioComposerContextChip.ExplicitReference (section ⑥ only).

    Carries no owner_account_id, room numbers, phone numbers, or private notes, and is never persisted to memory.
    """
    kind: str  # 'place' | 'hotel' | 'tripStop' | 'scanAsset' | 'city' | 'trip'
    id: str
    label_zh: str = ''
    label_en: str = ''
    city: City | str | None = None
    address_zh: str | None = None

    def __post_init__(self):
        if type(self.kind) is not str or self.kind not in ATTACHED_ENTITY_KINDS:
            raise ValueError('attached_entity kind')
        if type(self.id) is not str or not self.id.strip() or len(self.id) > MAX_ENTITY_ID_CHARS or _has_control(self.id):
            raise ValueError('attached_entity id')
        if type(self.label_zh) is not str or type(self.label_en) is not str:
            raise ValueError('attached_entity labels must be strings')
        zh, en = self.label_zh.strip(), self.label_en.strip()
        if not zh and not en:
            raise ValueError('attached_entity requires label_zh or label_en')
        if len(zh) > MAX_ENTITY_LABEL_CHARS or len(en) > MAX_ENTITY_LABEL_CHARS or _has_control(zh) or _has_control(en):
            raise ValueError('invalid attached_entity label')
        object.__setattr__(self, 'id', self.id.strip())
        object.__setattr__(self, 'label_zh', zh)
        object.__setattr__(self, 'label_en', en)
        if self.city is not None and not isinstance(self.city, City):
            cleaned_city = _clean_optional_text(self.city, 'attached_entity.city', MAX_ENTITY_LABEL_CHARS)
            object.__setattr__(self, 'city', cleaned_city)
        object.__setattr__(self, 'address_zh', _clean_optional_text(self.address_zh, 'attached_entity.address_zh', MAX_ENTITY_LABEL_CHARS))


@dataclass(frozen=True)
class VisualInput:
    """Read-only validated structured Scan context slot reserved for Milestone C (section ⑥ only).

    Accepts structured metadata only — never raw image bytes, arbitrary URLs, or model instructions.
    """
    scan_mode: str = 'ask'  # 'ask' | 'menu' | 'shop'
    barcode: str | None = None
    quoted_price_cny: str | None = None
    crop_label: str | None = None
    ocr_excerpt: str | None = None
    input_kind: str | None = None  # 'image_crop' | 'barcode' | 'manual_quote' | None

    def __post_init__(self):
        if type(self.scan_mode) is not str or self.scan_mode not in SCAN_MODES:
            raise ValueError('visual_input scan_mode')
        if self.input_kind is not None and (type(self.input_kind) is not str or self.input_kind not in SCAN_INPUT_KINDS):
            raise ValueError('visual_input input_kind')
        barcode = _clean_optional_text(self.barcode, 'visual_input.barcode', MAX_SCAN_BARCODE_CHARS)
        if barcode is not None and not all(('a' <= c <= 'z') or ('A' <= c <= 'Z') or ('0' <= c <= '9') for c in barcode):
            raise ValueError('visual_input barcode must be ASCII alphanumeric')
        object.__setattr__(self, 'barcode', barcode)
        price = _clean_optional_text(self.quoted_price_cny, 'visual_input.quoted_price_cny', 16)
        if price is not None and not _valid_price_cny(price):
            raise ValueError('visual_input quoted_price_cny must be a canonical non-negative decimal')
        object.__setattr__(self, 'quoted_price_cny', price)
        object.__setattr__(self, 'crop_label', _clean_optional_text(self.crop_label, 'visual_input.crop_label', MAX_SCAN_LABEL_CHARS))
        if self.ocr_excerpt is not None:
            if type(self.ocr_excerpt) is not str:
                raise ValueError('visual_input.ocr_excerpt must be a string or None')
            excerpt = _strip_controls_and_format(self.ocr_excerpt)
            if not excerpt:
                excerpt = None
            elif len(excerpt) > MAX_SCAN_OCR_CHARS:
                excerpt = excerpt[:MAX_SCAN_OCR_CHARS]
            object.__setattr__(self, 'ocr_excerpt', excerpt)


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
    # Milestone A (#3587) dynamic first-class situational slots — section ⑥ only, never in prefix_key().
    journey_city: City | str | None = None
    attached_entity: AttachedEntity | None = None
    visual_input: VisualInput | None = None

    def __post_init__(self):
        if self.journey_city is not None and not isinstance(self.journey_city, City):
            object.__setattr__(self, 'journey_city', _clean_optional_text(self.journey_city, 'journey_city', MAX_ENTITY_LABEL_CHARS))
        if self.attached_entity is not None and not isinstance(self.attached_entity, AttachedEntity):
            raise ValueError('attached_entity must be an AttachedEntity or None')
        if self.visual_input is not None and not isinstance(self.visual_input, VisualInput):
            raise ValueError('visual_input must be a VisualInput or None')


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
    # P08: concrete DB snapshot timestamp paired with the handles rendered in `saved` (excluded from equality
    # so existing TripFile value comparisons stay unchanged).
    as_of: datetime | None = field(default=None, compare=False)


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
    # Optional ServicePrefs / PlanningSlots passed through to render_memory_prose when CJ_LIO_MEMORY_PROSE=on.
    service_prefs: object = None
    planning_slots: object = None
    # Optional decision overlay (g2c-picks-overlay.1 dict or candidate sequence) and HardConstraint tuple.
    decision_overlay: object = None
    decision_constraints: tuple = ()
    # Codex P1 #4: optional ephemeral ActiveDecisionState (section ⑥/⑦ only; never persisted to memory).
    active_decision: object = None
    # Milestone C (#3589): optional pending MemoryToastBlock/dict items for light in-chat Undo/Dismiss notice.
    memory_toasts: tuple = ()
    # Codex P1 #5: optional draft schedule spec dict for `OR-Tools 9.15` hard-feasibility check in `trip_draft_plan`.
    draft_schedule: object = None
    # v3 cross-review: optional tombstone-preserving EntityRefSnapshot (section ⑥ only, never prefix_key()).
    entity_refs: object = None
    # T03: optional targets excluded by a mixed "forget/ignore X, also ask Y" turn; applied across both
    # `history` and `earlier` summaries in context assembly.
    erased_targets: tuple = ()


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
class DualFormResult:
    """Manus-inspired dual-form tool result (#3588 Milestone B).

    - `evidence`: full structured object (dict/list/str) kept in code-side `EvidenceStore` for `cards.py`, `blocks.py`,
      and `verify.py` (retains `place_id`, coordinates, verified dates, image keys, prices, routes, source URLs).
    - `model_summary`: compact human-readable fact summary sent to model Context (strips internal IDs & verbose metadata
      to save tokens and prevent internal-ID leaks).
    """
    evidence: object
    model_summary: str
    ok: bool = True
    sources: tuple = ()
    show: tuple = ()
    sent: bool = field(default=True, compare=False)

    @property
    def content(self):
        return self.model_summary

    def evidence_text(self):
        if isinstance(self.evidence, str):
            return self.evidence
        return json.dumps(self.evidence, ensure_ascii=False, separators=(',', ':'), sort_keys=True)

    def as_tool_result(self):
        return ToolResult(self.model_summary, ok=self.ok, sources=self.sources, show=self.show, sent=self.sent)


class EvidenceStore:
    """Code-side store of structured tool evidence collected across a turn (#3588 Milestone B).

    Never injected wholesale into model context; read by `blocks.py`, `cards.py`, and `verify._sourced`.
    """

    def __init__(self):
        self.entries = []
        self._place_meta = {}
        self._verified_places = set()
        self._prices = set()
        self._texts = []
        self.kb_grounding = None
        self.kb_blocks = ()
        self.kb_places = ()
        self.kb_booking_rules = ()
        self.kb_turn_cities = ()

    def record_kb_grounding(self, grounding, *, records):
        """Record Section ⑥ KB grounding blocks, local places, and booking rules for Step 6 verification."""
        self.kb_grounding = grounding
        blocks = tuple(records.get('blocks') or ())
        places = tuple(records.get('places') or ())
        rules = tuple(records.get('booking_rules') or ())
        self.kb_blocks = blocks
        self.kb_places = places
        self.kb_booking_rules = rules
        self.kb_turn_cities = tuple(records.get('turn_cities') or ())
        official_sources = tuple(
            Source(key, title, url)
            for key, title, url in (records.get('official_sources') or ())
            if isinstance(url, str) and url.startswith('https://')
        )
        if blocks:
            self.add('domain_kb_grounding', list(blocks), sources=official_sources)
        if places:
            self.add('local_places_kb', list(places))
        if rules:
            self.add('local_booking_rules_kb', list(rules))

    @staticmethod
    def _unwrap_tool_payloads(tool_name, parsed):
        """Yield `(effective_tool_name, payload_dict)` for both bare payloads and formal `results[*].result` envelopes."""
        if isinstance(parsed, dict):
            yield tool_name, parsed
            results = parsed.get('results')
            if isinstance(results, list):
                for item in results:
                    if not isinstance(item, dict):
                        continue
                    inner = item.get('result')
                    inner_name = item.get('name') or item.get('tool') or tool_name
                    if isinstance(inner, str):
                        try:
                            inner = json.loads(inner)
                        except (ValueError, TypeError):
                            inner = None
                    if isinstance(inner, dict):
                        yield inner_name, inner
                    elif isinstance(inner, list):
                        for elem in inner:
                            if isinstance(elem, dict):
                                yield inner_name, elem
        elif isinstance(parsed, list):
            for elem in parsed:
                if isinstance(elem, dict):
                    yield tool_name, elem

    def add(self, tool_name, raw_evidence, *, sources=()):
        parsed = raw_evidence
        raw_text = raw_evidence if isinstance(raw_evidence, str) else json.dumps(
            raw_evidence, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
        if isinstance(raw_evidence, str):
            try:
                parsed = json.loads(raw_evidence)
            except (ValueError, TypeError):
                parsed = None
        self.entries.append(dict(tool=tool_name, raw=raw_text, structured=parsed, sources=tuple(sources)))
        self._texts.append(raw_text)
        if parsed is not None:
            self._index_structured(parsed)
            extra_rules = []
            extra_places = []
            extra_blocks = []
            for eff_name, payload in self._unwrap_tool_payloads(tool_name, parsed):
                if eff_name in ('lookup_local_place', 'local_places_kb', 'lookup_booking_rule') or 'places' in payload or 'booking_rules' in payload or 'booking_rule' in payload:
                    for p in (payload.get('places') or ()):
                        if isinstance(p, dict):
                            if isinstance(p.get('place_id'), str) and p['place_id']:
                                extra_places.append(p)
                            if isinstance(p.get('booking_rule'), dict):
                                extra_rules.append(p['booking_rule'])
                    for r in (payload.get('booking_rules') or ()):
                        if isinstance(r, dict) and r.get('rule_id'):
                            extra_rules.append(r)
                    if isinstance(payload.get('booking_rule'), dict):
                        extra_rules.append(payload['booking_rule'])
                    if isinstance(payload.get('rule'), dict) and payload['rule'].get('rule_id'):
                        extra_rules.append(payload['rule'])
                if eff_name == 'search_domain_kb':
                    for entry in (payload.get('entries') or ()):
                        if isinstance(entry, dict) and entry.get('entry_id'):
                            extra_blocks.append(entry)
            if extra_rules:
                existing_ids = {r.get('rule_id') for r in self.kb_booking_rules if isinstance(r, dict)}
                added = []
                for r in extra_rules:
                    rid = r.get('rule_id')
                    if rid and rid not in existing_ids:
                        existing_ids.add(rid)
                        added.append(r)
                if added:
                    self.kb_booking_rules = (*self.kb_booking_rules, *added)
            if extra_places:
                existing_pids = {p.get('place_id') for p in self.kb_places if isinstance(p, dict)}
                added_places = []
                for p in extra_places:
                    pid = p.get('place_id')
                    if pid and pid not in existing_pids:
                        existing_pids.add(pid)
                        added_places.append(p)
                if added_places:
                    self.kb_places = (*self.kb_places, *added_places)
            if extra_blocks:
                existing_eids = {b.get('entry_id') for b in self.kb_blocks if isinstance(b, dict)}
                added_blocks = []
                for b in extra_blocks:
                    eid = b.get('entry_id')
                    if eid and eid not in existing_eids:
                        existing_eids.add(eid)
                        added_blocks.append(b)
                if added_blocks:
                    self.kb_blocks = (*self.kb_blocks, *added_blocks)

    def _index_structured(self, node):
        if isinstance(node, list):
            for item in node:
                self._index_structured(item)
            return
        if not isinstance(node, dict):
            return
        place_id = node.get('place_id')
        if isinstance(place_id, str) and place_id:
            meta = self._place_meta.setdefault(place_id, {})
            for dst, keys in (
                ('title', ('title', 'name_en', 'name', 'name_zh')),
                ('subtitle', ('subtitle', 'name_zh', 'address_zh')),
                ('media_key', ('media_key', 'image_key', 'thumb_key')),
                ('verified_at', ('verified_at', 'observed_at')),
            ):
                if dst not in meta:
                    for k in keys:
                        val = node.get(k)
                        if isinstance(val, str) and val.strip():
                            meta[dst] = val.strip()
                            break
            if node.get('verified_status') == 'verified' or node.get('verified') is True:
                self._verified_places.add(place_id)
        for pkey in ('quoted_price_cny', 'sample_min_cny', 'sample_max_cny', 'price_cny', 'price', 'cost', 'taxi_cost'):
            val = node.get(pkey)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                normalized = f'{val:g}'
                self._prices.add(normalized)
                if float(val).is_integer():
                    self._prices.add(str(int(val)))
                else:
                    self._prices.add(f'{float(val):.2f}')
            elif isinstance(val, str) and val.strip():
                s = val.strip()
                self._prices.add(s)
                if _valid_price_cny(s):
                    whole, dot, frac = s.partition('.')
                    if dot and frac.rstrip('0'):
                        self._prices.add(f'{whole}.{frac.rstrip("0")}')
                    else:
                        self._prices.add(whole)
        for value in node.values():
            if isinstance(value, (dict, list)):
                self._index_structured(value)

    def texts(self):
        return tuple(self._texts)

    def place_meta(self, place_id):
        return dict(self._place_meta.get(place_id, {}))

    def has_verified_status(self, place_id):
        return place_id in self._verified_places

    def record_verified(self, place_id, verified_status):
        """Record a code-computed verification status (e.g. from `decision.decide_from_evidence` overlay check)."""
        if isinstance(place_id, str) and place_id and verified_status == 'verified':
            self._verified_places.add(place_id)

    def has_price(self, price_cny):
        if not isinstance(price_cny, str):
            return False
        s = price_cny.strip()
        if s in self._prices:
            return True
        if _valid_price_cny(s):
            whole, dot, frac = s.partition('.')
            trimmed = f'{whole}.{frac.rstrip("0")}' if (dot and frac.rstrip('0')) else whole
            return trimmed in self._prices
        return False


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
    no_think: bool = False  # #2505: True only when strict allowlist no_think_admissible + CJ_LIO_NO_THINK=1 on attempt 0
    model_id: str | None = None  # [Harness-KB-3] (#2969): tiered DashScope Qwen override when CJ_LIO_HARNESS_TIERED_QWEN=1


@dataclass(frozen=True)
class ModelTurn:
    text: str = ''
    tool_calls: tuple = ()  # ToolCall
    message: dict | None = None  # the assistant message to send back verbatim (keeps reasoning_content)
    finish: str = 'stop'
    usage: Usage = Usage()
    thinking_mode: str | None = None  # #2505 P1-1: effective provider thinking mode ('disabled'|'low'|'high'|'max')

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
    evidence_store: object = None  # optional EvidenceStore (#3588 Milestone B)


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
    blocks: tuple = ()  # additive blocks.1 representation (#3588 Milestone B); keeps `cards` 100% unchanged


@dataclass(frozen=True)
class TurnResult:
    kind: str  # 'reply' | 'declined'
    reply: Reply | None = None
    reason: str | None = None  # why a declined turn goes back to the old chain
    trace: dict = field(default_factory=dict)
    # Internal structured per-turn KB grounding bundle (`kb_harness_bridge.TurnGroundingResult`) for PR 2 projection
    # and Step 6 verification; never serialized into prefix_key() or exposed as PII.
    grounding_bundle: object = field(default=None, compare=False)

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
