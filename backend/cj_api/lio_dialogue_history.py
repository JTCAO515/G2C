"""CJ_LIO_DIALOGUE_HISTORY (off by default): the ordinary answer sees the real back-and-forth (P0-A, five-traveler drill 12-08).

Without it the read-only answer context is the traveler's earlier originals and the current text, all as user messages (the
older CJ_LIO_ASSISTANT_CONTEXT, the last three replies cut to 400 characters, was retired in #2657). The model read eight
unanswered user messages as one eight-part question and answered the old ones again. With the switch on and the account named in
CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON, every earlier original is followed by one assistant message:

* the visible text of its completed RUN, cut to REPLY_CHARACTERS with a marked cut;
* a fixed placeholder when that RUN failed, was cancelled, is unknown or gave no text, so it never looks like a question
  still waiting for an answer;
* a different fixed placeholder when the account ever paused, withdrew or erased a Memory item (or that cannot be read): a
  reply may repeat Memory injected into its RUN, and there is no stored time or epoch on a RUN or on a pause to tell which
  replies came before the stop, so no reply text is used at all (the same rule as lio_assistant_context; docs/memory.md:
  stopping use excludes later context). The placeholder says the message was answered, without the answer.

The traveler originals, their order and their source references are exactly those of the switch-off context; only assistant
messages are added. A reply is data the model wrote: it is never a planning source, and its text is not added to intake or
planning (CJ_LIO_INTAKE_TURNS gives the intake the placeholders alone, see `intake_turns`).

The list is required (not set, empty or unreadable: off for everybody); the exact value `all` turns it on for every signed-in
account. A switch value other than 0 or 1 is off with a warning, never a failed answer.
"""
import json
import logging
import os

from psycopg import Error as DatabaseError

from .lio_assistant_context import visible_replies

SWITCH = 'CJ_LIO_DIALOGUE_HISTORY'
SUBJECTS = 'CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON'
# #2654: the same shape for the planning intake, with placeholders only. Its own switch, '0' or '1'.
INTAKE_SWITCH = 'CJ_LIO_INTAKE_TURNS'
EVERYONE = 'all'
REPLY_CHARACTERS = 1500
TRUNCATED = {'zh': '（已截断）', 'en': ' (truncated)'}
NO_ANSWER = {'zh': '（这一轮没有给出回答）', 'en': '(No answer was given for this message.)'}
NOT_SHOWN = {'zh': '（这一轮已经回答过，回答内容不在这里显示）', 'en': '(This message was answered; the answer is not shown here.)'}
_audit = logging.getLogger('cj_usage.audit')


def dialogue_history_enabled(binding):
    """binding.scope is read only once the switch is 1: with it off nothing else is touched."""
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_DIALOGUE_HISTORY_INVALID value_length=%d', len(value))
        return False
    if value == '0':
        return False
    scope = binding.scope
    if scope is None:
        return False
    raw = os.environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return False
    if raw == EVERYONE:
        return True
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or len(set(subjects)) != len(subjects) or any(type(s) is not str or not s for s in subjects):
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        _audit.warning('LIO_DIALOGUE_HISTORY_SUBJECTS_UNREADABLE')
        return False
    from .local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}


def _localized(base, extra_name, locale):
    from .i18n_locales import FALLBACK_LOCALE, i18n_7lang_enabled
    if not i18n_7lang_enabled():
        return base['zh' if locale == 'zh' else FALLBACK_LOCALE]
    from .lio_harness import history as harness_history
    from .lio_harness.data import pick_localized
    return pick_localized(base, getattr(harness_history, extra_name), locale)


def cut(text, language='zh'):
    text = text.strip()
    return text if len(text) <= REPLY_CHARACTERS else text[:REPLY_CHARACTERS].rstrip() + _localized(TRUNCATED, 'TRUNCATED_I18N', language)


def read_answers(database, binding, message_ids, mask=None):
    """(replies, answered). replies: {message_id: visible text} of completed RUNs with text; None when no reply text may be
    used (Memory was ever stopped, or that is unreadable), and then answered holds the ids whose RUN completed with text.
    With a P-3 `mask` (#2643): the replies it does not withhold, and in answered the ids answered but withheld; a mask that
    went stale or cannot be applied falls back to the rule above. Raises DatabaseError when the RUN rows cannot be read."""
    if mask is not None:
        from .lio_memory_mask import masked_replies
        masked = masked_replies(database, binding, mask, message_ids)
        if masked is not None:
            return masked
    replies = visible_replies(database, binding, message_ids)
    if replies is not None:
        return {mid: text for mid, text in replies.items() if text.strip()}, set()
    return None, answered_ids(database, binding, message_ids)


def answered_ids(database, binding, message_ids):
    """The earlier messages among `message_ids` whose RUN completed with text. Reads no reply text. Raises DatabaseError."""
    with database.connect(binding.scope) as db:
        # Only whether each RUN completed with text: no reply text is returned.
        rows = db.execute(
            'SELECT m.message_id FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
            'WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s AND m.sequence<%s AND m.message_id=ANY(%s) '
            "AND r.status='completed' AND EXISTS(SELECT 1 FROM cj_run_event e WHERE e.scope=m.scope AND e.run_id=m.run_id "
            "AND e.kind='text_delta' AND length(btrim(e.value,E' \\t\\r\\n'))>0)",
            (binding.scope, binding.conversation_id, binding.generation, binding.message_sequence,
             list(message_ids))).fetchall()
    return {row[0] for row in rows}


def intake_turns_enabled():
    """CJ_LIO_INTAKE_TURNS (#2654): off unless exactly 1; any other value is off with a warning."""
    value = os.environ.get(INTAKE_SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_INTAKE_TURNS_INVALID value_length=%d', len(value))
        return False
    return value == '1'


def intake_turns(database, binding, messages, refs, locale):
    """The intake's labelled originals with one assistant message after each earlier one: that it was answered, or that it
    was not. Never the answer itself. The intake's parser checks that a quote is in a traveler original, not that the value
    came from the quote, so a reply shown here could become a trip constraint behind a traveler's "ok" (#2654).
    `messages`: the originals oldest first, the current one last; `refs` is aligned with all but the last. Unchanged when
    they do not line up or the RUN rows cannot be read."""
    if not refs or len(messages) != len(refs) + 1:
        return messages
    try:
        answered = answered_ids(database, binding, [ref['message_id'] for ref in refs])
    except DatabaseError:
        _audit.info('LIO_INTAKE_TURNS_SKIPPED run_id=%s reason=runs_unavailable', binding.run_id)
        return messages
    shown = []
    for message, ref in zip(messages, refs):
        state = NOT_SHOWN if ref['message_id'] in answered else NO_ANSWER
        extra = 'NOT_SHOWN_I18N' if state is NOT_SHOWN else 'NO_ANSWER_I18N'
        shown += [message, dict(role='assistant', content=_localized(state, extra, locale))]
    return [*shown, messages[-1]]


def traveler_message(text):
    """Mark a traveler quote of the reserved Memory prefix before masking can
    change the bytes cleanup uses to distinguish that quote from a real slot."""
    from cj_message.lio_plan_memory import MEMORY_PREFIX
    from .lio_harness.switch import pii_mask_enabled
    if text.startswith(MEMORY_PREFIX) and pii_mask_enabled():
        text = 'Traveler: ' + text
    return dict(role='user', content=text)


def alternate(history, texts, refs, replies, answered, locale):
    """history, then each earlier original followed by one assistant message, then the current text.

    texts: earlier originals oldest first plus the current text last; refs: aligned with texts[:-1].
    replies: {message_id: text} or None (no reply text may be used); answered: ids known to have a reply when replies is None,
    and (P-3) ids answered but withheld when replies is a dict.
    """
    if not texts:
        raise ValueError('current original text required')
    prior, current = texts[:-1], texts[-1]
    if len(prior) != len(refs):
        raise ValueError('aligned original references required')
    messages = list(history)
    for text, ref in zip(prior, refs):
        messages.append(traveler_message(text))
        mid = ref['message_id']
        if replies is None:
            reply = (_localized(NOT_SHOWN, 'NOT_SHOWN_I18N', locale) if mid in answered
                     else _localized(NO_ANSWER, 'NO_ANSWER_I18N', locale))
        else:
            reply = (cut(replies[mid], locale) if mid in replies
                     else _localized(NOT_SHOWN, 'NOT_SHOWN_I18N', locale) if mid in answered
                     else _localized(NO_ANSWER, 'NO_ANSWER_I18N', locale))
        messages.append(dict(role='assistant', content=reply))
    messages.append(traveler_message(current))
    return messages


def roles(messages, current_index):
    letters = {'system': 's', 'user': 'u', 'assistant': 'a'}
    return ''.join('U' if index == current_index else letters.get(m.get('role'), '?') for index, m in enumerate(messages))


def answer_context(database, binding, history, texts, refs, question, *, mask=None):
    """The alternating context, or None when the RUN rows cannot be read (the caller keeps the switch-off context).

    Placeholders follow the answer language: the interface language of this message, then the question's own wording,
    as the worker chooses it."""
    try:
        from cj_message.lio_context import answer_locale, selected_lio_original_for
        original = selected_lio_original_for(database, binding)
        locale = answer_locale(question, None if original is None else original.locale)
        replies, answered = read_answers(database, binding, [ref['message_id'] for ref in refs], mask)
    except DatabaseError:
        _audit.info('LIO_ANSWER_CONTEXT_SKIPPED run_id=%s reason=replies_unavailable', binding.run_id)
        return None
    messages = alternate(history, texts, refs, replies, answered, locale)
    if replies is not None:
        # P-3 follow-up (#2643): the replies `alternate` shows as text (a placeholder is not noted).
        from cj_message.lio_context_given import note
        note(getattr(binding,'run_id',None), replies=[ref['message_id'] for ref in refs if ref['message_id'] in replies])
    _audit.info('LIO_ANSWER_CONTEXT run_id=%s roles=%s chars=%d', binding.run_id, roles(messages, len(messages) - 1),
                sum(len(m['content']) for m in messages if type(m.get('content')) is str))
    return messages
