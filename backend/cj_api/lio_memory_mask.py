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
  added, so reading it changes nothing earlier and never relaxes anything.
* An account of more than MAX_SCAN messages (one read of MAX_SCAN + 1 rows tells) is weighed as before #3016, within
  the references' own conversation only (`Mask.within_conversation`), never the whole account again: erased originals
  are still dropped and stopped origins still masked, exactly as before (review of #3023, B1; 总控 1014). That rule
  cannot see another conversation's erased originals or withheld replies, so a context record naming a message
  outside the conversation cannot release the reply after a stop, even with an empty Memory list (#3022).
  HarnessState.load records a RUN that was handed another
  conversation's turns under such a mask incomplete (`fail`).
* A record that says its RUN had no Memory run at all counts as given no Memory item (it is not withheld under the
  "ever stopped" rule above for want of a `lio_memory_given` record).
* A historical request to remove a preference can name it again. Treat that request as another masked
  original for the reply graph, without changing the stored source, erasure fence or the traveler's current turn.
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
from functools import lru_cache
from hashlib import sha256
import json
import logging
import re

from cj_strict_json import compact

from cj_memory.given import GIVEN_EFFECT, item_digest, mask_enabled, parse_given
from cj_message.lio_context_given import CONTEXT_EFFECT, ContextGiven, message_digest, parse_context

PLACEHOLDER = {
    'zh': '（这条消息里有你已停用或删除的记忆内容，这里不再显示）',
    'en': '(This message held memory you stopped or deleted; it is not shown here.)',
    'fr': '(Ce message contenait une mémoire que vous avez désactivée ou supprimée ; elle n’est plus affichée ici.)',
    'ja': '（このメッセージには、停止または削除した記憶の内容が含まれているため表示されません）',
    'ru': '(Это сообщение содержало отключённую или удалённую память; оно здесь не отображается.)',
    'es': '(Este mensaje contenía una memoria que desactivaste o eliminaste; no se muestra aquí.)',
    'ko': '(이 메시지에는 중지하거나 삭제한 기억 내용이 포함되어 있어 표시되지 않습니다.)',
    'de': '(Diese Nachricht enthielt einen deaktivierten oder gelöschten Eintrag und wird hier nicht angezeigt.)',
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
    # Weighed within the references' own conversation only (the account is past MAX_SCAN): the rule before #3016. A
    # RUN handed another conversation's turns under it must not get a complete record (HarnessState.load calls `fail`).
    within_conversation: bool = False


def _epoch(db, scope):
    row = db.execute('SELECT epoch FROM cj_memory_scope WHERE scope=%s', (scope,)).fetchone()
    return None if row is None else row[0]


MAX_SCAN = 1000   # messages of one account judged one by one; more: within one conversation (the rule before #3016)

# Every original of the account but the current RUN's own (every conversation and generation, earlier or later than
# the current one), with the time the worker took it (its RUN's expiry; none when not taken yet). One row past
# MAX_SCAN is enough to know the account is weighed within one conversation instead.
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


# A deletion request can repeat the value in a second traveler message (#2643). This is a
# history filter only. It neither executes a command nor changes the erasure association.
_REMOVE = re.compile(
    r"\b(?:delete|erase|forget|remove|clear|wipe|stop using|don['’]t use|do not use)\b|"
    r"删除|删掉|删了|清除|清空|忘掉|忘记|去掉|停用|取消|别再用|不要再用|"
    r"(?<![a-z])(?:supprimer|supprimez?|effacer|effacez?|oublier|oubliez?|retirer|retirez?|enlever|enl[eè]vez?|"
    r"arr[eê]te[rz]? d['’]utiliser|n['’]utilise[zr]? plus|ne plus utiliser)(?![a-z])|"
    r"削除|消去|忘れ(?:て|る|ろ)?|消して|消す|クリア|停止|使わないで|外して|"
    r"(?<![а-я])(?:удал(?:ить|ите|и)|сотр(?:ите|и)|стереть|заб(?:удьте|удь|ыть)|очист(?:ить|ите|и)|"
    r"убер(?:ите|и)|убрать|переста(?:ньте|нь) использовать|не использ(?:уйте|уй))(?![а-я])|"
    r"(?<![a-z])(?:eliminar|elimine|elimina|borrar|borre|borra|olvidar|olvide|olvida|quitar|quite|quita|"
    r"deja(?:r)? de usar|no uses? m[aá]s)(?![a-z])|"
    r"삭제|지워|지우|잊어|잊으|제거|초기화|중지|사용하지\s*마|쓰지\s*마", re.I)
_NEGATED = re.compile(r"(?:\b(?:not|never|don['’]?t|ne|no)|(?<![а-я])не|不要|别|不用|不必|不想|不能|勿)\s*$", re.I)
_NEGATED_AFTER_CJK = re.compile(r"^\s*(?:しないで|しません|しない|ないで|ません|ない|하지\s*마|마세요)")
_KEEP = re.compile(
    r"\b(?:but|except|keep|retain|instead of|rather than|not(?! too\b)|mais|sauf|garder|garde|conserver|"
    r"pero|excepto|mantener|mant[eé]n|guardar|guarda)\b|"
    r"(?<![а-я])(?:но|кроме|оставь|сохрани)(?![а-я])|"
    r"但|保留|留下|别删|不要删|しかし|ただし|残して|残す|하지만|그러나|제외|남겨|유지", re.I)
_JOIN = re.compile(
    r"\b(?:and|or|plus|as well as|et|ou|y|o)\b|(?<![а-я])(?:и|или)(?![а-я])|"
    r"以及|还有|或者|[和与及或、，,&/]|と|や|および|그리고|및", re.I)
_DETERMINER = re.compile(
    r"^(?:(?:all(?: of)?|both(?: of)?|my|your|that|this|the|those|these|saved|stored|"
    r"toutes?|tous|mes|ma|mon|vos|les?|la|des?|todas?|todos|mis|mi|tus|los|las|el|"
    r"все|мои|мою|мое|мой|эти|это|내|나의|모든|그)\s+)+|"
    r"^(?:我的?|你的?|那个|那条|所有|全部|私の|すべての|全部の|その)", re.I)
_MEMORY = re.compile(
    r"\b(?:preferences?|memor(?:y|ies)|prefer(?:red)?|remember(?:ed)?|"
    r"pr[eé]f[eé]rences?|m[eé]moires?|souvenirs?|preferencias?|memorias?|recuerdos?)\b|"
    r"(?<![а-я])(?:памят\w*|предпочтени\w*|заметк\w*)(?![а-я])|"
    r"记忆|偏好|喜好|习惯|记录|记住|喜欢|記憶|メモリ|メモリー|好み|嗜好|設定|기억|선호(?:도)?|취향|메모", re.I)
_OBJECT_EDGES = " \t,，、:：~～…—–‘’“”「」『』《》'\""
_COURTESY = re.compile(
    r"(?:\b(?:please|(?:thanks|thank you)(?: a lot| very much| so much)?|s['’]il vous pla[iî]t|merci|por favor|gracias)|"
    r"(?<![а-я])(?:пожалуйста|спасибо)(?![а-я])|"
    r"谢谢[你您]?[啊呀啦]?|多谢|麻烦了|辛苦了|好吗|可以吗|お願いします|ください|제발|부탁해|감사)$", re.I)
_CJK_ONLY_VERB = re.compile(r'[\u4e00-\u9fff]')
_KANA_CORE_MASK = re.compile(r'[\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff]')


def _slots(text, forms):
    # "slow-pace" in a removal and "slow-paced trips" in the source name the same slot.
    normalized = re.sub(r'[-‐‑–—]+', ' ', text)
    return {form for form in forms if form.search(text) or (normalized != text and form.search(normalized))}


def _removal_targets(clause, forms):
    """Yield the targeted slots per instruction. An empty set means an explicit but untyped removal."""
    from cj_message.lio_memory_commands import classify

    # Reuse R-0 for whole commands. The history can also contain a request with named values
    # that was handled as ordinary conversation, never itself an instruction to the store.
    command = classify(clause)
    if command is not None and command.kind == 'forget':
        yield _slots(clause, forms)
        return

    verbs = list(_REMOVE.finditer(clause))
    for index, verb in enumerate(verbs):
        # Adjacent commands have separate objects, including any route or keep qualifier.
        left = verbs[index - 1].end() if index else 0
        right = verbs[index + 1].start() if index + 1 < len(verbs) else len(clause)
        before = clause[left:verb.start()]
        is_zh_verb = _CJK_ONLY_VERB.search(verb[0]) is not None and _KANA_CORE_MASK.search(clause) is None
        front = re.search(r'[把将]([^把将]+)$', before) if is_zh_verb else None
        if _NEGATED.search(before[:front.start()] if front else before):
            continue
        if not verb[0].isascii() and not is_zh_verb and _NEGATED_AFTER_CJK.search(clause[verb.end():right]):
            continue
        # The object is before the verb with 把/将, otherwise after it. A keep clause
        # is not a removal target. "Do not use" is a removal verb, unlike "do not delete".
        obj = front[1].removesuffix('给') if front else _KEEP.split(clause[verb.end():right], 1)[0]
        obj = _COURTESY.sub('', obj.strip(_OBJECT_EDGES)).rstrip(_OBJECT_EDGES).removesuffix('吧')
        if (not verb[0].isascii() and not is_zh_verb and _MEMORY.search(before)
                and not _MEMORY.search(obj)):
            obj = before
        elif not obj and not verb[0].isascii() and _MEMORY.search(before):
            obj = before
        obj = _DETERMINER.sub('', obj.strip(_OBJECT_EDGES)).strip(_OBJECT_EDGES)
        # Exclude descriptions and itinerary edits before interpreting a list. In
        # "My preference is clear weather and quiet hotels", clear is an adjective.
        clear = verb[0].casefold() == 'clear'
        memory = _MEMORY.search(obj)
        if clear and not _MEMORY.match(obj) and (
                re.search(r"\b(?:is|are|prefer|like|enjoy)\s*$", before, re.I)
                or re.search(r"\b(?:is|are) (?:my|our) preferences?\b", obj, re.I)):
            continue
        if not memory and re.search(r"\bfrom\b.*\b(?:itinerary|route|schedule|plan)\b|从.*(?:行程|路线|日程|计划)", obj, re.I):
            continue

        # Modifiers may surround any object, so use the same bounded preference
        # forms as for a stopped source. Only a fully understood list can prove
        # disjointness. Never discard an unknown object and trust the remainder.
        parts = [part.strip(_OBJECT_EDGES) for part in _JOIN.split(obj)]
        matches = [_slots(part, forms) for part in parts if part]
        if any(matches):
            yield set().union(*matches) if all(matches) else set()
        elif memory and (not clear or _MEMORY.match(obj)):
            yield set()


# A single booking operation, never a preference clause or a second object.
# Require a bare, recognised hotel description, not arbitrary text between the nouns.
_BOOKING = re.compile(
    r"(?:(?:please |(?:can|could) you (?:please )?)?remove (?:my|the) (?:booking|reservation) at "
    r"(?:the|a) (?P<en>[a-z-]+ hotel)|"
    r"(?:请|麻烦)?(?:帮我)?取消(?:我)?在(?P<zh>[一-鿿]+酒店)的(?:预订|预定))[.!?。！？]?", re.I)


def _booking_only(text):
    from .lio_memory_preferences import _FORMS
    match = _BOOKING.fullmatch(text.strip())
    if not match:
        return False
    hotel = match['en'] or match['zh']
    form = _FORMS['lodging.style'].fullmatch(hotel)
    return form is not None and (form['en'] or form['zh']) == hotel


def _stopped_origins(db, scope):
    """All historical links plus whether every stopped item has a current link.

    A manual item may have no origin at all. Edits replace the source without
    removing the earlier links. A NULL row signals an unlinked current source.
    """
    origin_refs = []
    current_sources_linked = True
    for (values,) in db.execute(
            "SELECT o.origin_refs FROM cj_memory_history_origin o JOIN cj_memory_item i USING(scope,item_id) "
            "WHERE o.scope=%s AND i.status IN ('disabled','withdrawn') "
            "UNION ALL SELECT NULL::jsonb WHERE EXISTS ("
            "SELECT 1 FROM cj_memory_item i WHERE i.scope=%s AND i.status IN ('disabled','withdrawn') "
            "AND NOT EXISTS (SELECT 1 FROM cj_memory_history_origin h WHERE h.scope=i.scope "
            "AND h.item_id=i.item_id AND h.source_id=i.source_id))", (scope, scope)).fetchall():
        values = json.loads(values) if type(values) is str else values
        if not values:
            current_sources_linked = False
            continue
        for ref in values:
            if type(ref) is not dict or type(ref.get('message_id')) is not str:
                current_sources_linked = False
                continue
            # Checked here, inside the read: a reference missing one is unreadable (None), never a
            # KeyError further on (review of #3023, nit 2).
            if type(ref.get('sequence')) is not int:
                raise ValueError('origin sequence')
            if type(ref.get('conversation_id')) is not str or type(ref.get('generation')) is not str:
                raise ValueError('origin conversation')
            origin_refs.append(ref)
    return origin_refs, current_sources_linked


def _removal_mentions(db, binding, stopped, ids, *, incomplete_sources, within=False):
    """Re-use the pilot preference forms to distinguish a deletion that names a different
    slot. Text is checked locally against its receipt, never returned or added to effects.
    When either side is ambiguous, protect the explicit memory removal, not ordinary turns.
    Return the full cutoff set and, separately, booking-only ids exempt from text masking.
    Beyond the account cap read only the same conversation (only the window if it too is long).
    """
    # A missing origin is a reason to check removal requests, even if it
    # leaves no id or fence. Never use another item's slot to clear a request.
    if not stopped and not incomplete_sources:
        return set(), set()
    if incomplete_sources:
        ids = [mid for mid in ids if mid not in stopped]
    if not ids:
        return set(), set()
    from cj_message.demo_dialogue import LIO_VERSION
    from .lio_state import _original_text
    from .lio_memory_gate import _forms
    from .lio_memory_preferences import _stated_any
    from psycopg import Error as DatabaseError

    where, params = 'scope=%s', (binding.scope,)
    if within:
        where += ' AND conversation_id=%s AND generation=%s AND sequence<%s'
        params += (binding.conversation_id, binding.generation, binding.message_sequence)
    try:
        rows = db.execute('SELECT message_id,conversation_id,input_sha256,raw_input FROM cj_message_receipt WHERE '
                          + where + ' AND demo_dialogue_protocol=%s AND message_id=ANY(%s)',
                          (*params, LIO_VERSION, ids)).fetchall()
    except DatabaseError as error:
        # None would give the legacy answer path the originals. Keep the erasure drops and hide the rest.
        _audit.info('LIO_MEMORY_MASK_REMOVAL_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return set(ids), set()

    forms = _forms()
    bookings = set()
    booking_safe = not within
    hidden, sources, removals = set(), {}, {}
    for mid, conversation, digest, raw in rows:
        text = _original_text(raw, conversation, mid, digest)
        if text is None:
            hidden.add(mid)
        elif mid in stopped:
            sources[mid] = _slots(text, forms)
            # A bare source such as "quiet hotel" could be repeated verbatim inside
            # the booking. Require every source to be a whole first-person statement.
            booking_safe = booking_safe and _stated_any(text)
        elif _REMOVE.search(text.replace('ё', 'е').replace('Ё', 'Е')):
            if booking_safe and _booking_only(text):
                bookings.add(mid)
            normalized = text.replace('ё', 'е').replace('Ё', 'Е')
            for clause in re.split(r'[.!?。！？;；\n]', normalized):
                for targets in _removal_targets(clause, forms):
                    if not targets:
                        hidden.add(mid)
                    else:
                        removals.setdefault(mid, set()).update(targets)
    # Only narrow by slot when every account fence was matched. Each scoped message
    # has one receipt and its full reference contributes one distinct digest. A local
    # match must not hide the fact that another chat's erased source is out of sight.
    unknown = incomplete_sources or not sources or sources.keys() != stopped or not all(sources.values())
    affected = set().union(*sources.values())
    hidden.update(mid for mid, targets in removals.items() if unknown or targets & affected)
    return hidden, bookings if booking_safe and not unknown else set()


def _conversation_windows(binding, refs):
    """The current conversation stops before this RUN, each other one at its last visible turn."""
    from types import SimpleNamespace

    groups = {}
    for ref in refs:
        groups.setdefault((ref['conversation_id'], ref['generation']), []).append(ref)
    for (conversation, generation), group in groups.items():
        here = (conversation, generation) == (binding.conversation_id, binding.generation)
        end = binding.message_sequence if here else max(r['sequence'] for r in group) + 1
        window = SimpleNamespace(scope=binding.scope, run_id=binding.run_id, conversation_id=conversation,
                                 generation=generation, message_sequence=end)
        yield window, group


def _timeline_over_limit(db, binding, refs, digest, epoch):
    dropped, masked, withheld = set(), set(), set()
    for window, group in _conversation_windows(binding, refs):
        ids = [ref['message_id'] for ref in group]
        rows = _read_within_conversation(db, window, ids, digest, timeline_refs=group)
        part = _within_conversation(epoch, group, ids, *rows)
        dropped.update(part.dropped)
        masked.update(part.masked)
        withheld.update(part.withheld)
    return Mask(epoch, frozenset(dropped), frozenset(masked), frozenset(withheld), within_conversation=True)


def read_mask(database, binding, refs, *, timeline=False):
    """The Mask for these original references (aligned with the answer context), or None when it cannot be decided.

    Weighed over the whole account (#3016): `binding` gives the scope and the current RUN (its own message is left
    out); the references may be of any conversation. Past MAX_SCAN, weighed within the binding's conversation only,
    as before #3016 (`Mask.within_conversation`). For a timeline, split by conversation only past the cap."""
    from psycopg import Error as DatabaseError
    ids = [ref['message_id'] for ref in refs]
    scope = binding.scope
    digest = sha256(scope.encode()).hexdigest()
    within = None
    try:
        with database.connect(scope) as db:
            epoch = _epoch(db, scope)
            receipts = db.execute(_RECEIPTS, (scope, binding.run_id, MAX_SCAN + 1)).fetchall()
            if len(receipts) > MAX_SCAN:
                # Past the limit (B1 of #3023): the reads of the rule before #3016, of this conversation only; the
                # account is not read again.
                if timeline:
                    return _timeline_over_limit(db, binding, refs, digest, epoch)
                within = _read_within_conversation(db, binding, ids, digest)
            else:
                if timeline:
                    known = {(mid, cid, gen, seq, sha) for mid, cid, gen, seq, sha, _ in receipts}
                    if any((r['message_id'], r['conversation_id'], r['generation'], r['sequence'],
                            r['input_sha256']) not in known for r in refs):
                        raise ValueError('timeline receipt mismatch')
                fenced = {row[0] for row in db.execute(
                    "SELECT reference_sha256 FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='message'",
                    (digest,)).fetchall()}
                active = {item_digest(row[0]) for row in db.execute(
                    "SELECT item_id FROM cj_memory_item WHERE scope=%s AND status='active'", (scope,)).fetchall()}
                origin_refs, current_sources_linked = _stopped_origins(db, scope)
                # Each message judged: its conversation (and generation), its sequence there, and when the worker took it.
                messages, erased = {}, set()
                for message_id, conversation_id, generation, sequence, input_sha256, taken in receipts:
                    messages[message_id] = ((conversation_id, generation), sequence, taken)
                    if fenced and ref_digest(dict(conversation_id=conversation_id, generation=generation, message_id=message_id,
                                                  sequence=sequence, input_sha256=input_sha256)) in fenced:
                        erased.add(message_id)
                origins = {ref['message_id'] for ref in origin_refs}
                ever_stopped = db.execute(
                    "SELECT EXISTS(SELECT 1 FROM cj_memory_item WHERE scope=%(scope)s AND status IN ('disabled','withdrawn')) "
                    "OR EXISTS(SELECT 1 FROM cj_memory_management_action WHERE scope=%(scope)s AND operation IN ('pause','withdraw')) "
                    "OR EXISTS(SELECT 1 FROM cj_memory_erasure_fence WHERE scope_digest=%(digest)s)",
                    dict(scope=scope, digest=digest)).fetchone()[0]
                given, contexts = {}, {}
                # Consecutive Memory effects often list the same items. Reuse only the last identical
                # payload's parse in this read, never a decision or a previous read's state.
                parse_last_given = lru_cache(maxsize=1)(parse_given)
                for message_id, value in db.execute(
                        _RECORDS, (scope, binding.run_id, GIVEN_EFFECT + '%', CONTEXT_EFFECT + '%')).fetchall():
                    if value.startswith(GIVEN_EFFECT):
                        record = parse_last_given(value)
                        _union(given, message_id, None if record is None else tuple(record))
                    elif value.startswith(CONTEXT_EFFECT):
                        _union(contexts, message_id, parse_context(value))
                mentions, bookings = _removal_mentions(
                    db, binding, origins | erased, list(messages),
                    incomplete_sources=not current_sources_linked or len(erased) != len(fenced))
    except (DatabaseError, ValueError, TypeError, KeyError) as error:
        _audit.info('LIO_MEMORY_MASK_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return None
    if within is not None:
        return _within_conversation(epoch, refs, ids, *within)
    for ref in refs:
        messages.setdefault(ref['message_id'], ((ref['conversation_id'], ref['generation']), ref['sequence'], None))
    dropped = frozenset(ref['message_id'] for ref in refs if ref_digest(ref) in fenced)
    # Keep every previous cutoff below. Only the extra match on the booking
    # text goes away; actual origins, erasure drops and reply evidence still apply.
    origins.update(mentions - bookings)
    masked = frozenset(mid for mid in ids if mid in origins) - dropped
    stopped_originals = origins | erased | dropped
    # The cutoffs of the rule before records: per conversation, the first sequence of a stopped origin or erased
    # original; across the account, when the worker took the first one of each conversation (None: not known).
    stops = [((ref['conversation_id'], ref['generation']), ref['sequence'], ref['message_id']) for ref in origin_refs]
    stops += [(messages[mid][0], messages[mid][1], mid) for mid in erased | dropped | mentions if mid in messages]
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
    return Mask(epoch, dropped, masked, frozenset(withheld_all & set(ids)) | dropped | masked,
                within_conversation=False)


def _merged(context_records):
    """The union of a RUN's complete `lio_context_given` records; None for none or an unreadable one."""
    if not context_records:
        return None
    if len(context_records) == 1:
        return context_records[0]
    return ContextGiven(
        any(c.memory for c in context_records), frozenset().union(*(c.originals for c in context_records)),
        frozenset().union(*(c.replies for c in context_records)), any(c.derived for c in context_records),
        frozenset().union(*(c.trips for c in context_records)),
        frozenset().union(*(c.drafts for c in context_records)))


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


def _read_within_conversation(db, binding, ids, digest, *, timeline_refs=None):
    """Read this conversation only. Untrusted cross-chat quotes must not get through via a Memory effect."""
    _audit.info('LIO_MEMORY_MASK_WITHIN_CONVERSATION run_id=%s reason=scan_limit', binding.run_id)
    scope = binding.scope
    fenced = {row[0] for row in db.execute(
        "SELECT reference_sha256 FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='message'",
        (digest,)).fetchall()}
    active = {item_digest(row[0]) for row in db.execute(
        "SELECT item_id FROM cj_memory_item WHERE scope=%s AND status='active'", (scope,)).fetchall()}
    origin_refs, current_sources_linked = _stopped_origins(db, scope)
    origins = {ref['message_id'] for ref in origin_refs}
    cutoff = min((ref['sequence'] for ref in origin_refs
                  if (ref['conversation_id'], ref['generation']) == (binding.conversation_id, binding.generation)),
                 default=None)
    # Every earlier original of this conversation, inside the window or not.
    receipts = db.execute(
        'SELECT message_id,sequence,input_sha256 FROM cj_message_receipt WHERE scope=%s '
        'AND conversation_id=%s AND generation=%s AND sequence<%s',
        (scope, binding.conversation_id, binding.generation, binding.message_sequence)).fetchall()
    if timeline_refs is not None:
        known = set(receipts)
        if any((r['message_id'], r['sequence'], r['input_sha256']) not in known for r in timeline_refs):
            raise ValueError('conversation receipt mismatch')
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
    # For a very long chat we only have effects for this window. A reply outside it
    # cannot be checked for indirect quotes, even if its receipt belongs to this chat.
    window_ids = set(ids)
    own = {message_digest(mid) for mid, _, _ in receipts if scan or mid in window_ids}
    untrusted = set()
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
        elif value.startswith(CONTEXT_EFFECT):
            context = parse_context(value)
            if context is not None and (not context.originals <= own or not context.replies <= own):
                untrusted.add(message_id)
                context = None
            _union(contexts, message_id, context)
    if ever_stopped:
        # Complete Memory effects (even []) say nothing about seeing another conversation.
        # Keep unverifiable replies out, including when several effects belong to one RUN.
        if timeline_refs is not None:
            untrusted.update(mid for mid in given if not contexts.get(mid))
        if untrusted:
            _audit.info('LIO_MEMORY_MASK_UNVERIFIED_CONTEXT run_id=%s replies=%d', binding.run_id, len(untrusted))
            for mid in untrusted:
                given[mid] = None
    if origins or fenced or not current_sources_linked:
        # A fenced source in a different conversation may be out of sight. Do not read
        # that conversation again; handle explicit removal requests here conservatively.
        window = [mid for mid, _, _ in receipts] if scan else ids
        mentions, _ = _removal_mentions(
            db, binding, origins | erased, window, within=True,
            incomplete_sources=not current_sources_linked or len(erased) != len(fenced))
        origins.update(mentions)
        for mid, sequence, _ in receipts:
            if mid in mentions:
                cutoff = sequence if cutoff is None else min(cutoff, sequence)
    return fenced, active, origins, cutoff, receipts, erased, ever_stopped, scan, given, contexts


def _within_conversation(epoch, refs, ids, fenced, active, origins, cutoff, receipts, erased, ever_stopped, scan,
                         given, contexts):
    """The per-conversation decision, including removal mentions, marked `within_conversation`."""
    dropped = frozenset(ref['message_id'] for ref in refs if ref_digest(ref) in fenced)
    masked = frozenset(mid for mid in ids if mid in origins) - dropped
    stopped_originals = origins | erased | dropped
    sequences = {ref['message_id']: ref['sequence'] for ref in refs}
    sequences.update({message_id: sequence for message_id, sequence, _ in receipts})
    order = sorted(sequences if scan else ids, key=sequences.get)
    withheld_all, withheld_digests = set(), set()
    bad_digests = {message_digest(mid) for mid in stopped_originals}
    for mid in order:
        # A long chat keeps the old cutoff even for a complete record. Its window's
        # context may only withhold more (e.g. a reply quoting a withheld reply).
        legacy = not scan and _withheld_in_conversation(
            mid, sequences[mid], cutoff, ever_stopped, active, given.get(mid, ()), (),
            stopped_originals, bad_digests, withheld_digests)
        if legacy or _withheld_in_conversation(mid, sequences[mid], cutoff, ever_stopped, active, given.get(mid, ()),
                                               contexts.get(mid, ()), stopped_originals, bad_digests, withheld_digests):
            withheld_all.add(mid)
            withheld_digests.add(message_digest(mid))
    return Mask(epoch, dropped, masked, frozenset(withheld_all & set(ids)) | dropped | masked,
                within_conversation=True)


def _withheld_in_conversation(mid, sequence, cutoff, ever_stopped, active, given_records, context_records,
                              stopped_originals, bad_digests, withheld_digests):
    """`_withheld` before #3016 (main before #3023, unchanged): one conversation, in sequence order.

    given_records / context_records: () no record, None an unreadable one, else the list of the RUN's parsed records."""
    context = _merged(context_records)
    if context is not None and context.derived:
        # It saw a Trip, draft, NEEDS or stored profile (reminders 618): until R-1a's clearing watermark (#2665) can
        # tell whether that version was cleared since, the rule before records; a withheld reply it saw still counts.
        return (_withheld_in_conversation(mid, sequence, cutoff, ever_stopped, active, given_records, (),
                                          stopped_originals, bad_digests, withheld_digests)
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
    from .i18n_locales import normalize_locale
    language = normalize_locale(locale, enabled=PLACEHOLDER)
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


def completed_replies(database, binding, message_ids, *, skip=()):
    """{message_id: visible text} of the completed RUNs, with text, of these earlier originals in this conversation. No
    Memory rule is applied here: the caller withholds by `Mask.withheld` and then checks `still_current`."""
    if not message_ids:
        return {}
    from .lio_assistant_context import _unproved_saves, apply_save_proof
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
        replies = {mid: text for mid, text in replies.items() if text.strip()}
        check_ids = [mid for mid in replies if mid not in skip]
        if check_ids:
            verdicts = _unproved_saves(db, binding, check_ids)
            for mid, (effect, question, demo_locale) in verdicts.items():
                replies[mid] = apply_save_proof(replies[mid], effect, question, demo_locale)
    return replies


def masked_replies(database, binding, mask, message_ids):
    """(replies, answered) under `mask`: replies not withheld, and the ids that were answered but withheld. None when the
    replies cannot be read or a Memory change committed meanwhile (the caller keeps the old rule)."""
    from psycopg import Error as DatabaseError
    try:
        texts = completed_replies(database, binding, message_ids, skip=mask.withheld)
    except DatabaseError:
        return None
    if not still_current(database, binding, mask):
        _audit.info('LIO_MEMORY_MASK_STALE run_id=%s', binding.run_id)
        return None
    replies = {mid: text for mid, text in texts.items() if mid not in mask.withheld}
    return replies, {mid for mid in texts if mid in mask.withheld}
