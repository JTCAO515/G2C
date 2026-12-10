"""P-3 (#2643, CJ_LIO_MEMORY_MASK, off by default): stopping one Memory item withholds only what could carry it.

Before this, an account that ever paused, withdrew or erased any Memory item got no earlier Lio reply at all in the answer
context (`lio_assistant_context._REPLY_ALLOWED`, `lio_dialogue_history`): there was no record of which replies had been
given which item. That rule stays as the fallback; with the switch on it is narrowed per item and per message:

* The worker records, for every answer it completes with a Memory run, the ids of every item it really handed the model
  (after the consent and health/religion guard), as the effect `lio_memory_given:{"item_sha256":[...]}`: `sha256(item_id)`
  only (`cj_memory.given`), an empty list when it gave none. `complete` is false when more ids were given than are recorded.
* An earlier reply is used only when its RUN carries a complete record and every digest in it is the digest of a still `active` item
  (compared with the same `cj_memory.given.item_digest`; an erased item's digest matches no active item). A
  reply with no record (older answers, planning answers) falls back to the old rule: withheld once the account ever
  stopped any item.
* An earlier traveler message that is the origin of a stopped item (`cj_memory_history_origin`) is replaced by a fixed
  placeholder, and its reply is withheld. The whole message, not the clause: the clause's position is not stored yet
  (R-1a #2665 adds it). A later reply may repeat the traveler's words it saw, whatever Memory it was given (review of
  #2726). Which replies saw them is read from `lio_context_given` (`cj_message.lio_context_given`, the P-3 follow-up):
  a reply is withheld when its RUN was given the text of a stopped origin or an erased original, or the text of a reply
  withheld for any reason here (followed to the fixed point, so the order of the rows does not matter). A reply with no
  complete record keeps the rule before records, inside the answer window or before it: withheld from the first stopped
  origin or erased original of its own conversation on (by sequence), and from the time the worker took the first one
  of any other conversation on (a RUN of the new chain was handed other conversations; an old record cannot tell which
  kind it is, so both apply, which is only stricter for the old chain).
* The whole account is weighed (#3016): the new chain's one timeline hands a RUN the turns of other conversations, and
  its record then names them. Every message of the account but the current RUN's own is judged (its receipt, its
  records, the fence), not only the earlier ones: a message taken after the current one cannot appear in an earlier
  reply's record (a RUN notes only what existed when it ran), and every rule here only withholds more when a message is
  added, so reading it changes nothing earlier and never relaxes anything. An account of more than MAX_SCAN messages
  gives None (the caller's old rule), with no further read.
* A record that says its RUN had no Memory run at all counts as given no Memory item (it is not withheld under the
  "ever stopped" rule above for want of a `lio_memory_given` record).
* An earlier traveler message under the erasure fence (`cj_memory_erasure_fence` kind `message`, the erased item's
  original evidence) is left out of the context together with its reply and its source reference, so the publication
  fence (`References.require_current`) is never handed an erased original. It never relaxes that fence.

Everything is read in the account's own scope: every statement names it (the fence by its scope digest), so another
account's messages, records, items and fence never count, whatever the row-level policy. The decision is taken
against the scope epoch read first and checked again after the reply text has been read; a stop committed in between
(every pause, withdrawal and erasure bumps the epoch) gives None, and the caller then uses the old all-or-nothing rule.
A read that fails also gives None.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import logging

from cj_strict_json import compact

from cj_memory.given import GIVEN_EFFECT, item_digest, mask_enabled, parse_given
from cj_message.lio_context_given import CONTEXT_EFFECT, ContextGiven, message_digest, parse_context

PLACEHOLDER = {
    'zh': '（这条消息里有你已停用或删除的记忆内容，这里不再显示）',
    'en': '(This message held memory you stopped or deleted; it is not shown here.)',
}
_audit = logging.getLogger('cj_usage.audit')


def ref_digest(ref):
    """The erasure fence digest of one original message reference (`cj_memory.erasure_fence.References`)."""
    return sha256(compact(ref, sort_keys=True, ensure_ascii=True, allow_nan=True)).hexdigest()


@dataclass(frozen=True)
class Mask:
    epoch: object            # the scope epoch the decision was taken at (None: no Memory scope yet)
    dropped: frozenset       # message ids left out with their reply and reference (erasure fence)
    masked: frozenset        # message ids whose text is the placeholder and whose reply is withheld
    withheld: frozenset      # message ids whose reply is withheld (includes dropped and masked)


def _epoch(db, scope):
    row = db.execute('SELECT epoch FROM cj_memory_scope WHERE scope=%s', (scope,)).fetchone()
    return None if row is None else row[0]


MAX_SCAN = 1000   # earlier messages of one account judged one by one; more: None (the caller keeps the old rule)

# Every earlier original of the account (every conversation and generation; not the current RUN's own message), with
# the time the worker took it (its RUN's expiry; none when not taken yet). One past MAX_SCAN is enough to stop.
_RECEIPTS = ('SELECT m.message_id,m.conversation_id,m.generation,m.sequence,m.input_sha256,r.expires_at '
             'FROM cj_message_receipt m LEFT JOIN cj_run_record r ON r.scope=m.scope AND r.run_id=m.run_id '
             'WHERE m.scope=%s AND m.run_id<>%s LIMIT %s')
# The records of those messages' RUNs (`lio_memory_given`, `lio_context_given`).
_RECORDS = ('SELECT m.message_id,e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) '
            "WHERE m.scope=%s AND m.run_id<>%s AND e.kind='effect_committed' AND (e.value LIKE %s OR e.value LIKE %s) "
            'ORDER BY m.message_id,e.sequence')


def _union(records, message_id, value):
    """Every record of a RUN counts (their union); one unreadable record makes the whole RUN None."""
    if message_id in records and (records[message_id] is None or value is None):
        records[message_id] = None
    else:
        records[message_id] = (records.get(message_id) or []) + [value] if value is not None else None


def read_mask(database, binding, refs):
    """The Mask for these original references (aligned with the answer context), or None when it cannot be decided.

    Weighed over the whole account (#3016): `binding` gives the scope and the current RUN (its own message is left
    out); the references may be of any conversation."""
    from psycopg import Error as DatabaseError
    ids = [ref['message_id'] for ref in refs]
    scope = binding.scope
    digest = sha256(scope.encode()).hexdigest()
    try:
        with database.connect(scope) as db:
            epoch = _epoch(db, scope)
            receipts = db.execute(_RECEIPTS, (scope, binding.run_id, MAX_SCAN + 1)).fetchall()
            if len(receipts) > MAX_SCAN:
                _audit.info('LIO_MEMORY_MASK_UNAVAILABLE run_id=%s error=scan_limit', binding.run_id)
                return None
            fenced = {row[0] for row in db.execute(
                "SELECT reference_sha256 FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='message'",
                (digest,)).fetchall()}
            active = {item_digest(row[0]) for row in db.execute(
                "SELECT item_id FROM cj_memory_item WHERE scope=%s AND status='active'", (scope,)).fetchall()}
            origin_refs = []
            for (values,) in db.execute(
                    "SELECT o.origin_refs FROM cj_memory_history_origin o JOIN cj_memory_item i USING(scope,item_id) "
                    "WHERE o.scope=%s AND i.status IN ('disabled','withdrawn')", (scope,)).fetchall():
                values = json.loads(values) if type(values) is str else values
                for ref in values:
                    if type(ref) is not dict or type(ref.get('message_id')) is not str:
                        continue
                    if type(ref.get('sequence')) is not int:
                        raise ValueError('origin sequence')
                    origin_refs.append(ref)
            ever_stopped = db.execute(
                "SELECT EXISTS(SELECT 1 FROM cj_memory_item WHERE scope=%(scope)s AND status IN ('disabled','withdrawn')) "
                "OR EXISTS(SELECT 1 FROM cj_memory_management_action WHERE scope=%(scope)s AND operation IN ('pause','withdraw')) "
                "OR EXISTS(SELECT 1 FROM cj_memory_erasure_fence WHERE scope_digest=%(digest)s)",
                dict(scope=scope, digest=digest)).fetchone()[0]
            given, contexts = {}, {}
            for message_id, value in db.execute(
                    _RECORDS, (scope, binding.run_id, GIVEN_EFFECT + '%', CONTEXT_EFFECT + '%')).fetchall():
                if value.startswith(GIVEN_EFFECT):
                    record = parse_given(value)
                    _union(given, message_id, None if record is None else tuple(record))
                elif value.startswith(CONTEXT_EFFECT):
                    _union(contexts, message_id, parse_context(value))
    except (DatabaseError, ValueError, TypeError, KeyError) as error:
        _audit.info('LIO_MEMORY_MASK_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return None
    # Each message judged: its conversation (and generation), its sequence there, and when the worker took it.
    messages, erased = {}, set()
    for message_id, conversation_id, generation, sequence, input_sha256, taken in receipts:
        messages[message_id] = ((conversation_id, generation), sequence, taken)
        if fenced and ref_digest(dict(conversation_id=conversation_id, generation=generation, message_id=message_id,
                                      sequence=sequence, input_sha256=input_sha256)) in fenced:
            erased.add(message_id)
    for ref in refs:
        messages.setdefault(ref['message_id'], ((ref['conversation_id'], ref['generation']), ref['sequence'], None))
    dropped = frozenset(ref['message_id'] for ref in refs if ref_digest(ref) in fenced)
    origins = {ref['message_id'] for ref in origin_refs}
    masked = frozenset(mid for mid in ids if mid in origins) - dropped
    stopped_originals = origins | erased | dropped
    # The cutoffs of the rule before records: per conversation, the first sequence of a stopped origin or erased
    # original; across the account, when the worker took the first one of each conversation (None: not known).
    stops = [((ref['conversation_id'], ref['generation']), ref['sequence'], ref['message_id']) for ref in origin_refs]
    stops += [(messages[mid][0], messages[mid][1], mid) for mid in erased | dropped if mid in messages]
    cutoffs, taken_first = {}, {}
    for key, sequence, mid in stops:
        cutoffs[key] = sequence if key not in cutoffs else min(cutoffs[key], sequence)
        taken = messages[mid][2] if mid in messages else None
        if key not in taken_first:
            taken_first[key] = taken
        elif taken_first[key] is not None:
            taken_first[key] = None if taken is None else min(taken_first[key], taken)
    bad_digests = {message_digest(mid) for mid in stopped_originals}
    withheld_all, seen_by = set(), {}
    for mid, (key, sequence, taken) in messages.items():
        context = _merged(contexts.get(mid, ()))
        late = (key in cutoffs and sequence >= cutoffs[key]) or any(
            other != key and (first is None or taken is None or first <= taken) for other, first in taken_first.items())
        if _withheld(mid, late, ever_stopped, active, given.get(mid, ()), context, stopped_originals, bad_digests):
            withheld_all.add(mid)
        if context is not None:
            for reply in context.replies:
                seen_by.setdefault(reply, []).append(mid)
    # The spread: a reply that saw a withheld reply is withheld, to the fixed point (whatever the order of the rows).
    queue = list(withheld_all)
    while queue:
        for mid in seen_by.get(message_digest(queue.pop()), ()):
            if mid not in withheld_all:
                withheld_all.add(mid)
                queue.append(mid)
    return Mask(epoch, dropped, masked, frozenset(withheld_all & set(ids)) | dropped | masked)


def _merged(context_records):
    """The union of a RUN's complete `lio_context_given` records; None for none or an unreadable one."""
    if not context_records:
        return None
    return ContextGiven(
        any(c.memory for c in context_records), frozenset().union(*(c.originals for c in context_records)),
        frozenset().union(*(c.replies for c in context_records)), any(c.derived for c in context_records))


def _withheld(mid, late, ever_stopped, active, given_records, context, stopped_originals, bad_digests):
    """Whether the reply to `mid` may repeat a stopped item or an erased or stopped original, before the spread (a reply
    with a context record is also withheld when it saw a withheld reply: `read_mask` follows that to the fixed point).

    late: past a cutoff of the rule before records. given_records: () no record, None an unreadable one, else the list
    of the RUN's parsed records. context: the RUN's merged context record, None when it has none."""
    if context is not None and context.derived:
        # It saw a Trip, draft, NEEDS or stored profile (reminders 618): until R-1a's clearing watermark (#2665) can
        # tell whether that version was cleared since, the rule before records; a withheld reply it saw still counts.
        return _withheld(mid, late, ever_stopped, active, given_records, None, stopped_originals, bad_digests)
    if given_records is None:
        memory = None                      # an unreadable Memory record
    elif given_records:
        memory = [d for record in given_records for d in record]
    else:
        # No Memory record: none given only when the context record says the RUN had no Memory run at all.
        memory = [] if context is not None and not context.memory else None
    if memory is None and ever_stopped:
        return True
    if memory is not None and any(d not in active for d in memory):
        return True
    if context is None:
        # No record of what this reply saw: from the first stopped origin or erased original on, of its own
        # conversation or of any other, it may repeat it (the rule before records).
        return late
    return mid in stopped_originals or bool(context.originals & bad_digests)


def still_current(database, binding, mask):
    """True when no Memory change committed since `mask` was read (same scope epoch); a failed read is False."""
    from psycopg import Error as DatabaseError
    try:
        with database.connect(binding.scope) as db:
            return _epoch(db, binding.scope) == mask.epoch
    except DatabaseError:
        return False


def apply_to_originals(mask, texts, refs, locale):
    """(texts, refs) with dropped originals left out and masked ones replaced; the current text (last) is unchanged."""
    language = 'zh' if locale == 'zh' else 'en'
    prior, current = texts[:-1], texts[-1]
    kept_texts, kept_refs = [], []
    for text, ref in zip(prior, refs):
        mid = ref['message_id']
        if mid in mask.dropped:
            continue
        kept_texts.append(PLACEHOLDER[language] if mid in mask.masked else text)
        kept_refs.append(ref)
    return (*kept_texts, current), tuple(kept_refs)


def log(binding, mask, replies):
    """Counts only."""
    _audit.info('LIO_MEMORY_MASK run_id=%s dropped=%d masked=%d withheld=%d replies=%d', binding.run_id,
                len(mask.dropped), len(mask.masked), len(mask.withheld), replies)


def completed_replies(database, binding, message_ids):
    """{message_id: visible text} of the completed RUNs, with text, of these earlier originals in this conversation. No
    Memory rule is applied here: the caller withholds by `Mask.withheld` and then checks `still_current`."""
    if not message_ids:
        return {}
    with database.connect(binding.scope) as db:
        rows = db.execute(
            'SELECT m.message_id,e.value FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
            'JOIN cj_run_event e USING(scope,run_id) WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s '
            "AND m.sequence<%s AND m.message_id=ANY(%s) AND r.status='completed' AND e.kind='text_delta' "
            'ORDER BY m.sequence,e.sequence',
            (binding.scope, binding.conversation_id, binding.generation, binding.message_sequence,
             list(message_ids))).fetchall()
    replies = {}
    for message_id, value in rows:
        replies[message_id] = replies.get(message_id, '') + value
    return {mid: text for mid, text in replies.items() if text.strip()}


def masked_replies(database, binding, mask, message_ids):
    """(replies, answered) under `mask`: replies not withheld, and the ids that were answered but withheld. None when the
    replies cannot be read or a Memory change committed meanwhile (the caller keeps the old rule)."""
    from psycopg import Error as DatabaseError
    try:
        texts = completed_replies(database, binding, message_ids)
    except DatabaseError:
        return None
    if not still_current(database, binding, mask):
        _audit.info('LIO_MEMORY_MASK_STALE run_id=%s', binding.run_id)
        return None
    replies = {mid: text for mid, text in texts.items() if mid not in mask.withheld}
    return replies, {mid for mid in texts if mid in mask.withheld}
