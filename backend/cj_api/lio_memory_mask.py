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
  withheld for any reason here (followed through the whole conversation, oldest first). A reply with no complete record
  keeps the rule before records: withheld from the first stopped origin or erased original of the conversation on,
  inside the answer window or before it; so does every reply of a conversation longer than MAX_SCAN messages.
* A record that says its RUN had no Memory run at all counts as given no Memory item (it is not withheld under the
  "ever stopped" rule above for want of a `lio_memory_given` record).
* An earlier traveler message under the erasure fence (`cj_memory_erasure_fence` kind `message`, the erased item's
  original evidence) is left out of the context together with its reply and its source reference, so the publication
  fence (`References.require_current`) is never handed an erased original. It never relaxes that fence.

Everything is read in the account's own scope. The decision is taken against the scope epoch read first and checked
again after the reply text has been read; a stop committed in between (every pause, withdrawal and erasure bumps the
epoch) gives None, and the caller then uses the old all-or-nothing rule. A read that fails also gives None.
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


MAX_SCAN = 1000   # earlier messages of one conversation judged one by one; more: the old rule for the window only


def _union(records, message_id, value):
    """Every record of a RUN counts (their union); one unreadable record makes the whole RUN None."""
    if message_id in records and (records[message_id] is None or value is None):
        records[message_id] = None
    else:
        records[message_id] = (records.get(message_id) or []) + [value] if value is not None else None


def read_mask(database, binding, refs):
    """The Mask for these original references (aligned with the answer context), or None when it cannot be decided."""
    from psycopg import Error as DatabaseError
    ids = [ref['message_id'] for ref in refs]
    scope = binding.scope
    digest = sha256(scope.encode()).hexdigest()
    try:
        with database.connect(scope) as db:
            epoch = _epoch(db, scope)
            fenced = {row[0] for row in db.execute(
                "SELECT reference_sha256 FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='message'",
                (digest,)).fetchall()}
            active = {item_digest(row[0]) for row in db.execute(
                "SELECT item_id FROM cj_memory_item WHERE scope=%s AND status='active'", (scope,)).fetchall()}
            origins, cutoff = set(), None
            for (values,) in db.execute(
                    "SELECT o.origin_refs FROM cj_memory_history_origin o JOIN cj_memory_item i USING(scope,item_id) "
                    "WHERE o.scope=%s AND i.status IN ('disabled','withdrawn')", (scope,)).fetchall():
                values = json.loads(values) if type(values) is str else values
                for ref in values:
                    if type(ref) is not dict or type(ref.get('message_id')) is not str:
                        continue
                    origins.add(ref['message_id'])
                    if (ref.get('conversation_id'), ref.get('generation')) == (binding.conversation_id, binding.generation):
                        sequence = ref.get('sequence')
                        if type(sequence) is not int:
                            raise ValueError('origin sequence')
                        cutoff = sequence if cutoff is None else min(cutoff, sequence)
            # Every earlier original of this conversation, inside the window or not.
            receipts = db.execute(
                'SELECT message_id,sequence,input_sha256 FROM cj_message_receipt WHERE scope=%s '
                'AND conversation_id=%s AND generation=%s AND sequence<%s',
                (scope, binding.conversation_id, binding.generation, binding.message_sequence)).fetchall()
            erased = set()
            for message_id, sequence, input_sha256 in receipts if fenced else ():
                ref = dict(conversation_id=binding.conversation_id, generation=binding.generation,
                           message_id=message_id, sequence=sequence, input_sha256=input_sha256)
                if ref_digest(ref) in fenced:
                    erased.add(message_id)
                    cutoff = sequence if cutoff is None else min(cutoff, sequence)
            ever_stopped = db.execute(
                "SELECT EXISTS(SELECT 1 FROM cj_memory_item WHERE scope=%(scope)s AND status IN ('disabled','withdrawn')) "
                "OR EXISTS(SELECT 1 FROM cj_memory_management_action WHERE scope=%(scope)s AND operation IN ('pause','withdraw')) "
                "OR EXISTS(SELECT 1 FROM cj_memory_erasure_fence WHERE scope_digest=%(digest)s)",
                dict(scope=scope, digest=digest)).fetchone()[0]
            # Within MAX_SCAN, the records of every earlier message (a reply may have shown one outside the window);
            # beyond it, the window's own Memory records only and the old rule.
            scan = len(receipts) <= MAX_SCAN
            given, contexts = {}, {}
            for message_id, value in db.execute(
                    'SELECT m.message_id,e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) '
                    'WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s AND m.sequence<%s '
                    + ('' if scan else 'AND m.message_id=ANY(%s) ') +
                    "AND e.kind='effect_committed' AND (e.value LIKE %s OR e.value LIKE %s) ORDER BY m.sequence,e.sequence",
                    (scope, binding.conversation_id, binding.generation, binding.message_sequence,
                     *(() if scan else (ids,)), GIVEN_EFFECT + '%', CONTEXT_EFFECT + '%')).fetchall():
                if value.startswith(GIVEN_EFFECT):
                    record = parse_given(value)
                    _union(given, message_id, None if record is None else tuple(record))
                elif scan and value.startswith(CONTEXT_EFFECT):
                    _union(contexts, message_id, parse_context(value))
    except (DatabaseError, ValueError, TypeError, KeyError) as error:
        _audit.info('LIO_MEMORY_MASK_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return None
    dropped = frozenset(ref['message_id'] for ref in refs if ref_digest(ref) in fenced)
    masked = frozenset(mid for mid in ids if mid in origins) - dropped
    stopped_originals = origins | erased | dropped
    sequences = {ref['message_id']: ref['sequence'] for ref in refs}
    sequences.update({message_id: sequence for message_id, sequence, _ in receipts})
    order = sorted(sequences, key=sequences.get) if scan else ids
    withheld_all, withheld_digests = set(), set()
    bad_digests = {message_digest(mid) for mid in stopped_originals}
    for mid in order:
        if _withheld(mid, sequences[mid], cutoff, ever_stopped, active, given.get(mid, ()),
                     contexts.get(mid, ()), stopped_originals, bad_digests, withheld_digests):
            withheld_all.add(mid)
            withheld_digests.add(message_digest(mid))
    return Mask(epoch, dropped, masked, frozenset(withheld_all & set(ids)) | dropped | masked)


def _withheld(mid, sequence, cutoff, ever_stopped, active, given_records, context_records, stopped_originals,
              bad_digests, withheld_digests):
    """Whether the reply to `mid` may repeat a stopped item or an erased or stopped original.

    given_records / context_records: () no record, None an unreadable one, else the list of the RUN's parsed records."""
    context = None if not context_records else ContextGiven(
        any(c.memory for c in context_records), frozenset().union(*(c.originals for c in context_records)),
        frozenset().union(*(c.replies for c in context_records)), any(c.derived for c in context_records))
    if context is not None and context.derived:
        # It saw a Trip, draft, NEEDS or stored profile (reminders 618): until R-1a's clearing watermark (#2665) can
        # tell whether that version was cleared since, the rule before records; a withheld reply it saw still counts.
        return (_withheld(mid, sequence, cutoff, ever_stopped, active, given_records, (), stopped_originals,
                          bad_digests, withheld_digests)
                or bool(context.replies & withheld_digests))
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
        # No record of what this reply saw: from the first stopped origin or erased original of the conversation on,
        # it may repeat it (the rule before records).
        return cutoff is not None and sequence >= cutoff
    return (mid in stopped_originals or bool(context.originals & bad_digests)
            or bool(context.replies & withheld_digests))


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
