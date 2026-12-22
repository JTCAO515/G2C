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

from cj_message.lio_memory_save_proof import EFFECT as SAVE_UNPROVED_EFFECT, without_unproved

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


def apply_save_proof(reply, effect, question, demo_locale):
    """Apply a stored save-proof verdict identically to `lio_dialogue_routes._message`."""
    if effect is None or not effect.startswith(SAVE_UNPROVED_EFFECT):
        return reply
    from cj_message.lio_context import answer_locale
    locale = answer_locale(question, demo_locale) if question is not None else demo_locale
    return without_unproved(reply, effect, locale == 'zh', question=question)


def _unproved_saves(db, binding, message_ids, *, guard_allowed=False):
    """{message_id: (effect, question, demo_locale)} for completed replies that recorded a save-proof verdict.
    Returns None when `guard_allowed` is True and Memory was stopped during the read."""
    if not message_ids:
        return {}
    from .lio_state import _original_text
    params = dict(
        scope=binding.scope,
        conversation=binding.conversation_id,
        generation=binding.generation,
        sequence=binding.message_sequence,
        ids=list(message_ids),
        save_unproved=SAVE_UNPROVED_EFFECT,
    )
    guard = _REPLY_ALLOWED if guard_allowed else 'TRUE'
    if guard_allowed:
        params['digest'] = sha256(binding.scope.encode()).hexdigest()
    sql = (
        'WITH verdicts AS ('
        'SELECT m.message_id,m.conversation_id,m.input_sha256,m.raw_input,m.demo_dialogue_locale,'
        '(SELECT ev.value FROM cj_run_event ev WHERE ev.scope=m.scope AND ev.run_id=m.run_id '
        "AND ev.kind='effect_committed' AND starts_with(ev.value,%(save_unproved)s) "
        'ORDER BY ev.sequence DESC LIMIT 1) AS effect '
        'FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
        'WHERE m.scope=%(scope)s AND m.conversation_id=%(conversation)s AND m.generation=%(generation)s '
        "AND m.sequence<%(sequence)s AND m.message_id=ANY(%(ids)s) AND r.status='completed') "
        f'SELECT CASE WHEN {guard} THEN message_id END,'
        f'CASE WHEN {guard} THEN conversation_id END,'
        f'CASE WHEN {guard} THEN input_sha256 END,'
        f'CASE WHEN {guard} THEN raw_input END,'
        f'CASE WHEN {guard} THEN demo_dialogue_locale END,'
        f'CASE WHEN {guard} THEN effect END '
        'FROM verdicts WHERE effect IS NOT NULL'
    )
    found = {}
    for message_id, conversation_id, digest, raw_input, demo_locale, effect in db.execute(sql, params).fetchall():
        if message_id is None:
            return None
        question = _original_text(raw_input, conversation_id, message_id, digest)
        found[message_id] = (effect, question, demo_locale)
    return found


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
        check_ids = [mid for mid, text in replies.items() if text.strip()]
        if check_ids:
            verdicts = _unproved_saves(db, binding, check_ids, guard_allowed=True)
            if verdicts is None:
                return None
            for mid, (effect, question, demo_locale) in verdicts.items():
                replies[mid] = apply_save_proof(replies[mid], effect, question, demo_locale)
    return replies

