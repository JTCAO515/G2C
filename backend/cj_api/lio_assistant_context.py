"""Visible Lio replies for the answer context: one reader and its Memory rule.

The answer context reads Lio's earlier replies only through the dialogue history
(lio_dialogue_history, CJ_LIO_DIALOGUE_HISTORY). The old switch
CJ_LIO_ASSISTANT_CONTEXT (W2-2, #1728), which added the last three replies cut
to 400 characters, was replaced by it and retired in #2657 (batch 1, PR-B).
What remains here is shared: the reply reader and the rule for when no reply
may be used at all.

A reply may repeat saved Memory that was injected into its RUN. The erasure
fence only covers an item's source originals, so once this traveler has ever
paused, withdrawn or erased a Memory item, no earlier reply is added at all
(review of #1827; docs/memory.md: stopping use excludes later context). The
erasure fence rows are never deleted, so an erased-and-cleaned item still
counts. A read failure also adds no reply.
"""
from hashlib import sha256
import logging

from psycopg import Error as DatabaseError

REPLY_CHARACTERS = 400
ELLIPSIS = '…'


def shorten(text, limit=REPLY_CHARACTERS):
    text = text.strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + ELLIPSIS


# The current item covers legacy disabled rows without a management action. The
# immutable action receipt survives resume. The erasure fence survives cleanup.
_REPLY_ALLOWED = (
    "NOT EXISTS(SELECT 1 FROM cj_memory_item WHERE scope=%(scope)s AND status IN ('disabled','withdrawn')) "
    "AND NOT EXISTS(SELECT 1 FROM cj_memory_management_action WHERE scope=%(scope)s AND operation IN ('pause','withdraw')) "
    "AND NOT EXISTS(SELECT 1 FROM cj_memory_erasure_fence WHERE scope_digest=%(digest)s)"
)


def visible_replies(database, binding, message_ids):
    """Completed reply text by original message, or None when the scope's history must be withheld."""
    if not message_ids:
        return {}
    params = dict(scope=binding.scope, digest=sha256(binding.scope.encode()).hexdigest())
    try:
        with database.connect(binding.scope) as db:
            if not db.execute('SELECT ' + _REPLY_ALLOWED, params).fetchone()[0]:
                return None
    except DatabaseError:
        logging.getLogger('cj_usage.audit').info('LIO_ASSISTANT_CONTEXT_SKIPPED reason=memory_state_unavailable')
        return None

    # A pause may commit after the first check. Decide whether to return the
    # non-null event text in the same statement that reads it.
    with database.connect(binding.scope) as db:
        rows = db.execute(
            'SELECT m.message_id,CASE WHEN ' + _REPLY_ALLOWED + ' THEN e.value END '
            'FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
            'JOIN cj_run_event e USING(scope,run_id) WHERE m.scope=%(scope)s AND m.conversation_id=%(conversation)s '
            "AND m.generation=%(generation)s AND m.sequence<%(sequence)s AND m.message_id=ANY(%(ids)s) "
            "AND r.status='completed' AND e.kind='text_delta' ORDER BY m.sequence,e.sequence",
            dict(params, conversation=binding.conversation_id, generation=binding.generation,
                 sequence=binding.message_sequence, ids=list(message_ids))).fetchall()
    replies = {}
    for message_id, value in rows:
        if value is None:
            return None
        replies[message_id] = replies.get(message_id, '') + value
    return replies

