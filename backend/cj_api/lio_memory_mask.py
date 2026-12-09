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
  placeholder, and its reply is withheld. So is every later reply of the same conversation (review of #2726): a reply may
  repeat the traveler's words it saw, whatever Memory it was given. The same holds from the first erased original on,
  inside the answer window or before it. The whole message, not the clause: the clause's position is not stored yet
  (R-1a #2665 adds it).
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
            if fenced:
                # Every earlier original of this conversation, inside the window or not, against the fence.
                for message_id, sequence, input_sha256 in db.execute(
                        'SELECT message_id,sequence,input_sha256 FROM cj_message_receipt WHERE scope=%s '
                        'AND conversation_id=%s AND generation=%s AND sequence<%s',
                        (scope, binding.conversation_id, binding.generation, binding.message_sequence)).fetchall():
                    ref = dict(conversation_id=binding.conversation_id, generation=binding.generation,
                               message_id=message_id, sequence=sequence, input_sha256=input_sha256)
                    if ref_digest(ref) in fenced:
                        cutoff = sequence if cutoff is None else min(cutoff, sequence)
            ever_stopped = db.execute(
                "SELECT EXISTS(SELECT 1 FROM cj_memory_item WHERE scope=%(scope)s AND status IN ('disabled','withdrawn')) "
                "OR EXISTS(SELECT 1 FROM cj_memory_management_action WHERE scope=%(scope)s AND operation IN ('pause','withdraw')) "
                "OR EXISTS(SELECT 1 FROM cj_memory_erasure_fence WHERE scope_digest=%(digest)s)",
                dict(scope=scope, digest=digest)).fetchone()[0]
            records = {}
            for message_id, value in db.execute(
                    'SELECT m.message_id,e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) '
                    'WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s AND m.sequence<%s AND m.message_id=ANY(%s) '
                    "AND e.kind='effect_committed' AND e.value LIKE %s ORDER BY m.sequence,e.sequence",
                    (scope, binding.conversation_id, binding.generation, binding.message_sequence, ids,
                     GIVEN_EFFECT + '%')).fetchall():
                # Every record of the RUN counts (their union); one unreadable record makes the whole RUN None.
                given = parse_given(value)
                if message_id in records and (records[message_id] is None or given is None):
                    records[message_id] = None
                else:
                    records[message_id] = (records.get(message_id) or []) + given if given is not None else None
    except (DatabaseError, ValueError, TypeError, KeyError) as error:
        _audit.info('LIO_MEMORY_MASK_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return None
    dropped = frozenset(ref['message_id'] for ref in refs if ref_digest(ref) in fenced)
    masked = frozenset(mid for mid in ids if mid in origins) - dropped
    withheld = set(dropped | masked)
    if cutoff is not None:
        # A reply may repeat any earlier traveler message it saw, not only the Memory it was given: from the first
        # origin of a stopped item or erased original of this conversation on, no reply is used.
        withheld.update(ref['message_id'] for ref in refs if ref['sequence'] >= cutoff)
    for mid in ids:
        given = records.get(mid)
        if given is None:
            if ever_stopped:
                withheld.add(mid)
        elif any(digest not in active for digest in given):
            withheld.add(mid)
    return Mask(epoch, dropped, masked, frozenset(withheld))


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
