"""Read the authenticated user's Lio message originals in conversation order."""
from dataclasses import dataclass
import hashlib
import json

from .demo_dialogue import (LIO_VERSION, LIO_VERSION_V3, LIO_VERSION_V4, admitted_dialogue,
    lio_conversation, has_new_lio_wire, has_exploration_wire)
from .domain import Command, InvalidInput, Unavailable
from .travel_reference import read_reference


PAGE_SIZE = 20


@dataclass(frozen=True)
class TimelineMessage:
    message_id: str
    run_id: str
    sequence: int
    text: str
    locale: str
    protocol: str = LIO_VERSION


@dataclass(frozen=True)
class TimelinePage:
    conversation_id: str | None
    generation: str | None
    messages: tuple[TimelineMessage, ...]
    next_before: str | None
    requires_new_lio: bool = False
    requires_exploration: bool = False


@dataclass(frozen=True)
class LatestMessage:
    conversation_id: str
    generation: str
    message_id: str
    run_id: str
    sequence: int


def original(service, message_id):
    with service.repository.transaction() as tx:
        tx.lock_scope()
        return original_in_transaction(tx, message_id)


def original_in_transaction(tx, message_id):
    """Read under the caller's existing canonical MESSAGE scope protection."""
    row = tx.cur.execute(
        'SELECT conversation_id,generation FROM cj_message_receipt WHERE scope=%s '
        'AND message_id=%s AND demo_dialogue_protocol=%s',
        (tx.scope, message_id, LIO_VERSION)).fetchone()
    if row is None:
        return None
    tx.chat(*row)
    stored = tx.find(message_id)
    read_reference(tx, stored)
    return stored


def read(service, conversation_id, before, *, multiple=False):
    with service.repository.transaction() as tx:
        return read_in_transaction(tx, conversation_id, before, multiple=multiple)


def read_in_transaction(tx, conversation_id, before, *, multiple=False):
    """The same page validation for ordinary and protected projection reads."""
    return _read_in_transaction(tx,conversation_id,before,multiple=multiple,exploration=False)


def read_exploration(service,conversation_id,before):
    with service.repository.transaction() as tx:
        return read_exploration_in_transaction(tx,conversation_id,before)


def read_exploration_in_transaction(tx,conversation_id,before):
    return _read_in_transaction(tx,conversation_id,before,multiple=True,exploration=True)


def _read_in_transaction(tx,conversation_id,before,*,multiple,exploration):
    conversation = lio_conversation(tx.scope)
    if conversation_id is not None and conversation_id != conversation:
        if not multiple:
            raise InvalidInput('invalid Lio conversation identifier')
        conversation = conversation_id
        head = tx.active_head(conversation)
        if head is None or not admitted_dialogue(tx, conversation, head.generation, lio=True):
            raise InvalidInput('invalid Lio conversation identifier')
    else:
        head = tx.active_head(conversation)
    if head is None:
        if before is not None:
            raise InvalidInput('invalid timeline cursor')
        return TimelinePage(None, None, (), None)
    requires_exploration=has_exploration_wire(tx,conversation,head.generation)
    if requires_exploration and not exploration:
        raise Unavailable('exploration conversation requires its selected reader')
    params = (tx.scope, conversation, head.generation, LIO_VERSION)
    sequence = None
    if before is not None:
        cursor = tx.cur.execute(
            'SELECT sequence FROM cj_message_receipt WHERE scope=%s AND conversation_id=%s '
            'AND generation=%s AND demo_dialogue_protocol=%s AND message_id=%s',
            (*params, before)).fetchone()
        if cursor is None:
            raise InvalidInput('invalid timeline cursor')
        sequence = cursor[0]
    rows = tx.cur.execute(
        'SELECT message_id,run_id,sequence,raw_input,input_sha256,demo_dialogue_locale,lio_wire_protocol FROM cj_message_receipt '
        'WHERE scope=%s AND conversation_id=%s AND generation=%s AND demo_dialogue_protocol=%s '
        'AND (%s::bigint IS NULL OR sequence<%s) ORDER BY sequence DESC LIMIT %s',
        (*params, sequence, sequence, PAGE_SIZE + 1)).fetchall()
    messages = []
    for mid, run_id, position, raw_input, digest, locale, protocol in reversed(rows[:PAGE_SIZE]):
        raw = bytes(raw_input)
        try:
            command = Command.parse_original(raw)
        except (ValueError, UnicodeError, KeyError) as exc:
            raise Unavailable('invalid original dialogue message') from exc
        if ((command.message_id, command.conversation_id) != (mid, conversation)
                or hashlib.sha256(raw).hexdigest() != digest):
            raise Unavailable('original dialogue binding changed')
        allowed=(None,LIO_VERSION_V3,LIO_VERSION_V4) if exploration else (None,LIO_VERSION_V3)
        if protocol not in allowed:
            raise Unavailable('original Lio wire capability unavailable')
        messages.append(TimelineMessage(mid, run_id, position, json.loads(command.raw)['text'], locale,
                                       LIO_VERSION if protocol is None else protocol))
    return TimelinePage(conversation, head.generation, tuple(messages),
                        messages[0].message_id if len(rows) > PAGE_SIZE else None,
                        has_new_lio_wire(tx, conversation, head.generation),requires_exploration)


def read_exploration_latest(service, conversation_id, limit=3):
    """The newest messages (at most `limit`, newest first) of the conversation, or (). Same conversation validation as the page read."""
    with service.repository.transaction() as tx:
        return _latest_in_transaction(tx, conversation_id, limit)


PLACE_CHECK_EFFECT = 'lio_place_check.1:'   # cj_api.lio_place_check.EFFECT, written only by a planning run


def read_place_checks(service, prefix, limit):
    """The newest `limit` stored place-check effects that start with `prefix` (one trip's, LIO-place-check.1) among the
    caller's own Lio messages in their active conversations, newest run first. Reads no message text; an erased conversation
    has no active head."""
    if type(prefix) is not str or not prefix.startswith(PLACE_CHECK_EFFECT) or len(prefix) > 512:
        raise InvalidInput('place check prefix required')
    if type(limit) is not int or not 1 <= limit <= 50:
        raise InvalidInput('bounded place check read required')
    pattern = prefix.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    with service.repository.transaction() as tx:
        # Newest first by the message's sequence in its conversation: a trip is bound to the one conversation whose plan
        # created it (its NEEDS binding), so all of one trip's effects share a conversation and its sequence orders them.
        rows = tx.cur.execute(
            'SELECT e.value FROM cj_message_receipt m '
            'JOIN cj_message_chat c ON c.scope=m.scope AND c.conversation_id=m.conversation_id AND c.generation=m.generation '
            'JOIN cj_run_event e ON e.scope=m.scope AND e.run_id=m.run_id '
            "WHERE m.scope=%s AND c.active AND m.demo_dialogue_protocol=%s AND e.kind='effect_committed' AND e.value LIKE %s "
            'ORDER BY m.sequence DESC, e.sequence DESC LIMIT %s',
            (tx.scope, LIO_VERSION, pattern, limit)).fetchall()
    return tuple(row[0] for row in rows)


def _latest_in_transaction(tx, conversation_id, limit):
    conversation = lio_conversation(tx.scope)
    if conversation_id is not None and conversation_id != conversation:
        conversation = conversation_id
        head = tx.active_head(conversation)
        if head is None or not admitted_dialogue(tx, conversation, head.generation, lio=True):
            raise InvalidInput('invalid Lio conversation identifier')
    else:
        head = tx.active_head(conversation)
    if head is None:
        return ()
    rows = tx.cur.execute(
        'SELECT message_id,run_id,sequence FROM cj_message_receipt '
        'WHERE scope=%s AND conversation_id=%s AND generation=%s AND demo_dialogue_protocol=%s '
        'ORDER BY sequence DESC LIMIT %s',
        (tx.scope, conversation, head.generation, LIO_VERSION, limit)).fetchall()
    return tuple(LatestMessage(conversation, head.generation, row[0], row[1], row[2]) for row in rows)
