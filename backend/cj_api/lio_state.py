"""The real StatePort of the new Lio chain: M-3 (#2654) and P-5 (#2645).

`HarnessState(database, ...).load(request)` reads the account's Lio messages and their RUNs and builds the TurnState
of docs/design/lio-harness-interfaces.md §3:

* one timeline: every active trip conversation of the account (JT 12-09, "one conversation"); service conversations
  are not read. A message id appears once.
* this stretch of chat (cj_api.lio_harness.history): the real traveler/Lio turns go to `history`, the stretches before
  it go to `earlier` as a by-day summary cut from the turns themselves (no model).
* the snapshot rule: `traveler`, `trip` and `earlier` are what held when the stretch began; what changed since goes to
  `updates`. Removals (a stopped or erased Memory item, a withdrawn diet note, a mask) apply at once, even when that
  changes the prefix (privacy before cache); `stretch.prefix_break` records it.
* the Memory mask (#2643) is the R line's: `masker(database, scope, turns)` returns the masked turns, or None when it
  cannot decide or its switch is off. Then nothing earlier is sent when the account ever stopped or erased Memory
  (or that cannot be read): the old all-or-nothing rule only hid replies, and across conversations it would send an
  erased original. `withheld` marks it. Turns it returns as `WithinConversation` were weighed within each turn's own
  conversation only (the account is past read_mask's MAX_SCAN, B1 of #3023): see the last condition below.
* an original under the erasure fence (`cj_memory_erasure_fence` kind `message`, the digest of its original reference)
  is never read into the history, whatever the mask says (#2717): erasure keeps `raw_input`, so its text is still in
  the receipt, and a history that carried it would make the publication fence refuse the whole turn. Read with the
  messages; a failing read raises like them.

Message times: receipts have no time column yet (#2742). The worker creates a message's RUN when it takes the
message, with `expires_at = now + RUN_RETENTION` fixed when run_worker builds the scope's host (once per loop), so the
time read here is `expires_at - RECEIVED_FROM_EXPIRY`: when the worker took the message, to the loop. A message the
worker has not taken yet has no RUN and is not read; the current one always has its RUN. Turns taken in one loop share
a time and keep conversation/sequence order. A test pins the constant to local_app.RUN_RETENTION.

P-3 follow-up (#2643): `load` notes (cj_message.lio_context_given) the earlier originals and replies it hands the models
(a placeholder still counts) and marks the RUN derived when it hands a stored planning context, a Trip, Trip changes or
write results. Conditions for #2687 when it wires the chain into the worker:
* `load` runs between the worker's `begin(run_id)` and `take(run_id, ...)`, inside `running(run_id)`, in the worker's
  own execution context (not another thread or process), so its notes and the noting cursor reach this RUN's record;
* every model call of the turn hands `refs(request)` to the worker's Memory fence
  (`_model_history(..., message_refs=...)`), and a turn whose `refs(request)` is None calls no model;
* the record's `memory` is true whenever `traveler_reader` hands Memory entries (the worker sets it from its Memory run
  today);
* when `trip_snapshot` can return the Trip id, note `trip=(trip_id, version)` with it (R-1a's clearing watermark);
* a RUN handed turns of another conversation gets a complete record like any other (#3016): read_mask weighs the whole
  account (every conversation's erased originals, stopped origins, records and withheld replies), so a reply that saw
  another conversation's turn is withheld exactly when that turn's original or reply is. Only when the masker cannot
  decide (None) is nothing earlier sent (`withheld`, above), and then nothing is noted. Past read_mask's MAX_SCAN the
  masker weighs each conversation on its own (`WithinConversation`), as before #3016, and cannot see another
  conversation's erased originals or withheld replies: a RUN handed another conversation's turns under it is recorded
  incomplete (`fail`), as every such RUN was before #3016, so it keeps the rule before records (B1 of #3023, 总控 1014).

The hooks of other lines default to nothing until they land; #2687 passes the real ones when it wires the chain:
`traveler_reader` (R-1), `trip_snapshot` / `trip_changes` (P4-d2, with `as_of` / `since` = stretch start),
`write_reader` (P4 write records, R write results), `safety_extract` (S-2) and `id_mask` (S-5).

Reads only; writes nothing. A failing main read raises (the host keeps the old chain for that turn).
"""
from collections import OrderedDict
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json
import logging
import threading

from psycopg import Error as DatabaseError

from cj_message.demo_dialogue import LIO_VERSION
from cj_message.domain import Command, InvalidInput
from cj_message.lio_context_given import fail, note, note_derived
from cj_strict_json import compact

from .lio_assistant_context import SAVE_UNPROVED_EFFECT, _REPLY_ALLOWED, apply_save_proof
from .lio_harness.context import text_mentions_target
from .lio_harness.data import City, Stretch, TravelerFile, TurnState
from .lio_harness.history import CHINA, EARLIER_DAYS, Turn, day_digest, history, layout

RECEIVED_FROM_EXPIRY = timedelta(days=30)  # must equal local_app.RUN_RETENTION (pinned by a test)
READ_DAYS = EARLIER_DAYS + 16  # enough to find a gap before this stretch and cover the summary window
PLANNING_CONTEXT = 'lio_planning_context.1:'  # local_lio_national.CONTEXT
# Old national planning statuses that wait for the traveler's answer: the next message belongs to that dialogue.
PLANNING_WAITS = ('needs_city', 'needs_details', 'ambiguous', 'confirmation_required', 'not_found', 'plan_preview')
_KEYS_KEPT = 4096
_audit = logging.getLogger('cj_usage.audit')

_READ = (
    'WITH here AS (SELECT r.expires_at FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
    'WHERE m.scope=%(scope)s AND m.message_id=%(message)s) '
    'SELECT m.conversation_id,m.generation,m.sequence,m.message_id,m.run_id,m.input_sha256,m.raw_input,r.status,'
    'r.expires_at,'
    "(SELECT string_agg(e.value,'' ORDER BY e.sequence) FROM cj_run_event e WHERE e.scope=m.scope AND e.run_id=m.run_id "
    "AND e.kind='text_delta'),"
    "(SELECT e.value FROM cj_run_event e WHERE e.scope=m.scope AND e.run_id=m.run_id AND e.kind='effect_committed' "
    'AND e.value LIKE %(context)s ORDER BY e.sequence DESC LIMIT 1),'
    'm.demo_dialogue_locale,'
    "(SELECT e.value FROM cj_run_event e WHERE e.scope=m.scope AND e.run_id=m.run_id AND e.kind='effect_committed' "
    'AND starts_with(e.value,%(save_unproved)s) ORDER BY e.sequence DESC LIMIT 1) '
    'FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
    'JOIN cj_message_chat c ON c.scope=m.scope AND c.conversation_id=m.conversation_id AND c.generation=m.generation '
    'CROSS JOIN here '
    "WHERE m.scope=%(scope)s AND c.active AND c.conversation_kind='trip' AND m.demo_dialogue_protocol=%(protocol)s "
    'AND r.expires_at<=here.expires_at AND r.expires_at>=here.expires_at-%(window)s')


_FENCED = "SELECT reference_sha256 FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='message'"


def fence_digest(conversation_id, generation, sequence, message_id, input_sha256):
    """The erasure fence digest of one original message (`cj_memory.erasure_fence.References.capture`; a test pins it)."""
    ref = dict(conversation_id=conversation_id, generation=generation, sequence=sequence, message_id=message_id,
               input_sha256=input_sha256)
    return sha256(compact(ref, sort_keys=True, ensure_ascii=True, allow_nan=True)).hexdigest()


def _original_text(raw, conversation_id, message_id, digest):
    """The traveler's text, or None when the original is gone (erased) or does not match its receipt."""
    if raw is None:
        return None
    try:
        command = Command.parse_original(bytes(raw))
        if (command.conversation_id != conversation_id or command.message_id != message_id
                or sha256(command.raw).hexdigest() != digest):
            return None
        text = json.loads(command.raw)['text']
    except (InvalidInput, ValueError, KeyError, TypeError):
        return None
    return text if type(text) is str else None


def _planning(value):
    try:
        return json.loads(value.removeprefix(PLANNING_CONTEXT))
    except (AttributeError, ValueError):
        return None


def _city(context):
    try:
        city = context['city']
        if city['status'] != 'resolved' or len(city['candidates']) != 1:
            return None
        name, adcode = city['candidates'][0]['name'], city['candidates'][0]['adcode']
    except (TypeError, KeyError, IndexError):
        return None
    if type(name) is str and name and type(adcode) is str and len(adcode) == 6 and adcode.isdigit():
        return City(name, adcode)
    return None


def _city_source(context, message_id):
    """The message a stored planning context's city was resolved from: as the old chain reads it
    (`resolved_city_source_message_id`, else the city fact's first source, else the context's own message)."""
    source = context.get('resolved_city_source_message_id')
    if source is None:
        refs = ((context.get('facts') or {}).get('city') or {}).get('sources') or ()
        source = refs[0].get('message_id') if refs and isinstance(refs[0], dict) else None
    return message_id if source is None else source


def _noted(entry):
    """One update line in ⑥ (App material): the entry may carry the traveler's words, so it stays on its line."""
    return f"Noted: {' '.join(entry.key.split())}: {' '.join(entry.text.split())}"


_OMITTED_PRIOR_PLACEHOLDER = {
    'zh': '（本轮已跳过相关内容）',
    'en': '[omitted from this turn]',
}


def _apply_historical_mixed_erasures(laid_earlier, laid_stretch, intact, locale):
    """T03: apply mixed "forget/ignore X, also ask Y" exclusions from prior turns chronologically.

    When a prior turn asked to skip/forget X (e.g. before a 6h+1s gap or 40-turn cut), earlier turns
    mentioning X (user or assistant echo) are omitted from `earlier` summaries and redacted in `stretch`,
    and the mixed turn itself keeps only its unrelated remainder when splittable (or is omitted when
    unsplittable or its reply repeated X). Unrelated turns stay untouched.
    """
    all_turns = [*laid_earlier, *laid_stretch]
    if not all_turns:
        return laid_earlier, laid_stretch
    from cj_message.lio_memory_commands import extract_mixed_erasure
    erasures = []
    for idx, turn in enumerate(all_turns):
        if turn.message_id not in intact:
            continue
        mixed = extract_mixed_erasure(turn.text, locale=locale)
        # Match lio_harness_host.py: only genuine mixed-intent erasures (with a follow-up remainder)
        # are applied here; pure memory-deletion requests without a durable in-chat erasure backend
        # stay governed by R-0 and CJ_LIO_MEMORY_MASK (#2643).
        if mixed is not None and mixed.remainder:
            erasures.append((idx, mixed))
    if not erasures:
        return laid_earlier, laid_stretch

    placeholder = _OMITTED_PRIOR_PLACEHOLDER['zh' if locale == 'zh' else 'en']
    erasure_by_idx = dict(erasures)
    split_at = len(laid_earlier)
    filtered_earlier = []
    filtered_stretch = []
    for idx, turn in enumerate(all_turns):
        active_targets = []
        for e_idx, mixed in erasures:
            if e_idx >= idx:
                for t in mixed.targets:
                    if t not in active_targets:
                        active_targets.append(t)
        is_earlier = idx < split_at
        if not active_targets:
            (filtered_earlier if is_earlier else filtered_stretch).append(turn)
            continue
        own_mixed = erasure_by_idx.get(idx)
        reply_hit = text_mentions_target(turn.reply, active_targets)
        if own_mixed is not None:
            # Keep only the unrelated remainder when cleanly splittable and neither remainder nor reply echoes X.
            if (own_mixed.remainder
                    and not text_mentions_target(own_mixed.remainder, active_targets)
                    and not reply_hit):
                cleaned = replace(turn, text=own_mixed.remainder)
                (filtered_earlier if is_earlier else filtered_stretch).append(cleaned)
            elif not is_earlier:
                filtered_stretch.append(replace(turn, text=placeholder, reply=None))
            continue
        if text_mentions_target(turn.text, active_targets) or reply_hit:
            if not is_earlier:
                new_text = placeholder if text_mentions_target(turn.text, active_targets) else turn.text
                new_reply = placeholder if (turn.reply is not None and reply_hit) else turn.reply
                filtered_stretch.append(replace(turn, text=new_text, reply=new_reply))
            continue
        (filtered_earlier if is_earlier else filtered_stretch).append(turn)
    return tuple(filtered_earlier), tuple(filtered_stretch)


class WithinConversation(tuple):
    """A masker's turns, each weighed within its own conversation only (lio_memory_mask past MAX_SCAN, B1 of #3023):
    a RUN handed another conversation's turns under it gets no complete record (`fail`)."""


class HarnessState:
    def __init__(self, database, *, masker=None, traveler_reader=None, trip_snapshot=None, trip_changes=None,
                 write_reader=None, safety_extract=None, id_mask=None):
        self.database = database
        self.masker = masker  # (database, scope, turns) -> tuple[Turn] | None
        self.traveler_reader = traveler_reader  # (scope) -> iterable of (FileEntry, changed_at)
        self.trip_snapshot = trip_snapshot  # (scope, as_of) -> TripFile | None
        self.trip_changes = trip_changes  # (scope, since, locale) -> tuple[str]
        self.write_reader = write_reader  # (scope, run_ids) -> tuple[WriteStatus]
        self.safety_extract = safety_extract  # (texts) -> tuple[FileEntry]
        self.id_mask = id_mask  # (text) -> str
        self._pending = OrderedDict()  # (scope, message_id) -> (stretch start, snapshot key), until commit
        self._committed = OrderedDict()  # (scope, stretch start) -> snapshot key of the last committed turn
        self._shown = OrderedDict()  # (scope, message_id) -> the references of the earlier originals load handed over
        # The three tables above may be reached from several worker threads (one per scope, in parallel).
        self._lock = threading.Lock()

    # Step 1 ---------------------------------------------------------------------------------------------------
    def load(self, request):
        scope = request.account
        with self._lock:
            # A retried message never reads the references of its last attempt (the early return below sets none).
            self._shown.pop((scope, request.message_id), None)
        rows, fenced = self._read(scope, request.message_id)
        turns, contexts = [], {}
        for (conversation, generation, sequence, mid, run, digest, raw, status, expires, reply, context,
             demo_locale, unproved_saves) in rows:
            text = _original_text(raw, conversation, mid, digest)
            erased = fence_digest(conversation, generation, sequence, mid, digest) in fenced
            if (text is None or erased) and mid != request.message_id:
                continue  # an erased or unreadable original is left out, never shown
            if mid != request.message_id and status == 'completed' and reply is not None and unproved_saves is not None:
                reply = apply_save_proof(reply, unproved_saves, text, demo_locale)
            turns.append(Turn(conversation, generation, sequence, mid, run, digest, expires - RECEIVED_FROM_EXPIRY,
                              request.text if mid == request.message_id else text, status, reply))
            if context is not None:
                contexts[mid] = _planning(context)
        current = next((turn for turn in turns if turn.message_id == request.message_id), None)
        if current is None:
            _audit.info('LIO_HARNESS_STATE run_id=%s outcome=no_current_message', request.run_id)
            return TurnState()
        prior = [turn for turn in turns if turn.message_id != current.message_id]
        masked, withheld, within_conversation = self._mask(scope, prior)
        before = set(prior)
        # #2951: the turns handed on as they were written (not erased, not a mask placeholder), before id_mask.
        intact = {turn.message_id for turn in masked if turn in before}
        # The turns whose text the mask replaced (a placeholder), before id_mask: their original was not handed over.
        # Narrower than "not intact": a turn whose reply alone was withheld still hands its original over.
        written = {turn.message_id: turn.text for turn in prior}
        placeholders = {turn.message_id for turn in masked if turn.text != written.get(turn.message_id)}
        count = len(prior) - len(masked) + sum(1 for turn in masked if turn not in before)
        if self.id_mask is not None:
            masked = [replace(turn, text=self.id_mask(turn.text),
                              reply=None if turn.reply is None else self.id_mask(turn.reply)) for turn in masked]
        laid = layout(masked, current)
        # Withheld: no earlier text is sent, but the stretch still begins where it really began (times only), so the
        # snapshot time and the prefix do not move every turn.
        bounds = layout(prior, current) if withheld else laid
        first = bounds.stretch[0] if bounds.stretch else current
        started, start_id = first.received_at, first.message_id
        updates = []
        traveler = self._traveler(scope, started, updates)
        traveler = self._safety(laid, started, traveler, updates)
        trip_reader = getattr(self.trip_snapshot, 'refresh_basis', None) or self.trip_snapshot
        trip = None if trip_reader is None else trip_reader(scope, started)
        # P08: pair `trip_changes` with the effective trip snapshot basis when a formal journey/Trip
        # was created, adopted, or version-advanced mid-stretch.
        trip_since = (
            trip.as_of
            if trip is not None and getattr(trip, 'as_of', None) is not None
            else started
        )
        changes = () if self.trip_changes is None else tuple(self.trip_changes(scope, trip_since, request.locale))
        updates += changes
        writes = () if self.write_reader is None else tuple(self.write_reader(scope, tuple(t.run_id for t in bounds.stretch)))
        if trip is not None or changes or writes:
            # Derived data handed to the models, whatever connection the hook used (review by R): the Trip, its
            # changes and write results keep the rule before records. TripFile has no Trip id yet; #2687 notes
            # trip=(trip_id, version) when its hook returns one, for R-1a's clearing watermark.
            note_derived(request.run_id)
        effective_earlier_turns, effective_stretch_turns = _apply_historical_mixed_erasures(
            laid.earlier, laid.stretch, intact, request.locale,
        )
        earlier = day_digest(effective_earlier_turns, started)
        same_chat = [turn for turn in prior if turn.conversation_id == current.conversation_id]
        latest = max(same_chat, key=lambda turn: turn.sequence, default=None)
        planning = None if latest is None else contexts.get(latest.message_id)
        # #2951 (#3030): not gated by CJ_LIO_MEMORY_MASK — the confirmed city is only handed on when the message it
        # was resolved from is handed on as written; a city read from an erased original, or one the mask made a
        # placeholder, is not handed on through the stored context.
        shown_ids = {turn.message_id for turn in (*laid.stretch, *laid.earlier)} & intact
        city = next((_city(contexts[t.message_id]) for t in sorted(same_chat, key=lambda t: t.sequence, reverse=True)
                     if contexts.get(t.message_id) is not None), None)
        if city is not None:
            source = next(t for t in sorted(same_chat, key=lambda t: t.sequence, reverse=True)
                          if contexts.get(t.message_id) is not None)
            if _city_source(contexts[source.message_id], source.message_id) not in shown_ids:
                city = None
        key = sha256(json.dumps([[(e.key, e.text, e.origin, e.safety) for e in traveler.entries],
                                 None if trip is None else [trip.saved, trip.preview, trip.version], earlier],
                                ensure_ascii=False).encode()).hexdigest()
        with self._lock:
            previous = self._committed.get((scope, start_id))
        self._remember(self._pending, (scope, request.message_id), (start_id, key))
        stretch = Stretch(start_id, started, len(laid.stretch), forced=laid.forced, masked=count, withheld=withheld,
                          prefix_break=None if previous is None else previous != key)
        # P-3 follow-up (#2643): the earlier originals and replies this RUN hands its models (the stretch as history,
        # the turns before it in the by-day summary), and the stored planning context (derived data) when one was read.
        shown = [turn for turn in (*laid.stretch, *laid.earlier) if turn.message_id != request.message_id]
        # A placeholder turn's original was not handed over, so it is not noted (R's review of #2966: noting it would
        # withhold every later reply that only saw the placeholder); its reply is None already.
        note(request.run_id, originals=[turn.message_id for turn in shown if turn.message_id not in placeholders],
             replies=[turn.message_id for turn in shown if turn.reply is not None])
        if within_conversation and any((turn.conversation_id, turn.generation)
                                       != (current.conversation_id, current.generation) for turn in shown):
            # B1 of #3023: masked within each conversation only (the account is past MAX_SCAN), so what this RUN saw
            # of another conversation was not weighed against the whole account: no complete record.
            fail(request.run_id)
        if contexts:
            note_derived(request.run_id)
        # #2687: the host hands these to the Memory fence with every model call of the turn (`refs`): the same turns as
        # the note above, a placeholder turn included (the fence is the stricter side). With `withheld` nothing was
        # handed over and this is (). Kept last, so a load that raised before here leaves no record (None).
        self._remember(self._shown, (scope, request.message_id), tuple(
            dict(conversation_id=turn.conversation_id, generation=turn.generation, sequence=turn.sequence,
                 message_id=turn.message_id, input_sha256=turn.input_sha256) for turn in shown))
        _audit.info('LIO_HARNESS_STATE run_id=%s turns=%d stretch_turns=%d earlier_turns=%d forced=%s masked=%d '
                    'withheld=%s', request.run_id, len(prior), len(laid.stretch), len(laid.earlier), laid.forced, count,
                    withheld)
        return TurnState(traveler=traveler, trip=trip, earlier=earlier, history=history(effective_stretch_turns, request.locale),
                         city=city, updates=tuple(updates), writes=writes,
                         legacy_planning_open=planning is not None and planning.get('status') in PLANNING_WAITS,
                         stretch=stretch)

    def refs(self, request):
        """The original references (`cj_memory.erasure_fence.References`) of every earlier traveler message the last
        `load` of this request handed over, in this stretch or in the by-day summary, of whatever conversation. () when
        it handed none. None when there is no such record (`load` was not called, raised, or found no current
        message): the host must then call no model, never read it as "nothing to check". A placeholder turn is
        included: its original is still what the turn stands for."""
        with self._lock:
            return self._shown.get((request.account, request.message_id))

    # Step 8 ---------------------------------------------------------------------------------------------------
    def commit(self, request, result):
        """Remembers this stretch's snapshot key so the next turn can tell whether ①–⑤a changed (in this process
        only: after a restart prefix_break is unknown). Writes nothing to the database."""
        with self._lock:
            pending = self._pending.pop((request.account, request.message_id), None)
        if pending is not None:
            start_id, key = pending
            self._remember(self._committed, (request.account, start_id), key)

    # ---------------------------------------------------------------------------------------------------------
    def _read(self, scope, message_id):
        with self.database.connect(scope) as db:
            rows = db.execute(_READ, dict(scope=scope, message=message_id, context=PLANNING_CONTEXT + '%',
                                          save_unproved=SAVE_UNPROVED_EFFECT,
                                          protocol=LIO_VERSION, window=timedelta(days=READ_DAYS))).fetchall()
            fenced = {row[0] for row in db.execute(_FENCED, (sha256(scope.encode()).hexdigest(),)).fetchall()}
        return rows, fenced

    def _mask(self, scope, prior):
        """(turns to use, withheld, within one conversation). The R line's mask when it decides; otherwise all or
        nothing."""
        if self.masker is not None and prior:
            masked = self.masker(self.database, scope, tuple(prior))
            if masked is not None:
                return list(masked), False, isinstance(masked, WithinConversation)
        if not prior:
            return [], False, False
        try:
            with self.database.connect(scope) as db:
                clear = db.execute('SELECT ' + _REPLY_ALLOWED,
                                   dict(scope=scope, digest=sha256(scope.encode()).hexdigest())).fetchone()[0]
        except DatabaseError:
            clear = False
        return (list(prior), False, False) if clear else ([], True, False)

    def _traveler(self, scope, started, updates):
        if self.traveler_reader is None:
            return TravelerFile()
        kept = []
        for entry, changed_at in self.traveler_reader(scope):
            if changed_at <= started:
                kept.append(entry)
            else:
                updates.append(_noted(entry))
        return TravelerFile(tuple(kept))

    def _safety(self, laid, started, traveler, updates):
        """S-2: diet, allergy and mobility said in the chat the model can see (the summary window), never long-term
        Memory. Said before the stretch: in the snapshot; said in it: an update; taken back: gone at once."""
        if self.safety_extract is None:
            return traveler
        first = started.astimezone(CHINA).date() - timedelta(days=EARLIER_DAYS - 1)
        before = [turn.text for turn in laid.earlier if turn.received_at.astimezone(CHINA).date() >= first]
        then = tuple(self.safety_extract(before))
        now = tuple(self.safety_extract([*before, *(turn.text for turn in laid.stretch)]))
        kept = [entry for entry in then if entry in now]
        updates += [_noted(entry) for entry in now if entry not in then]
        return TravelerFile((*traveler.entries, *kept))

    def _remember(self, table, key, value):
        with self._lock:
            table[key] = value
            table.move_to_end(key)
            while len(table) > _KEYS_KEPT:
                table.popitem(last=False)
