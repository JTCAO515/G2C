"""R-0 (#2660, CJ_LIO_MEMORY_COMMANDS): the worker side of `cj_message.lio_memory_commands`.

Only called with the switch on and a Lio answer (`locale` set) that has memory extraction configured. Two entry points:

* `respond` runs before planning. A memory command (`classify`) is answered here with a fixed sentence built from what
  really happened (the guarded saved items, the consent state, this turn's extraction outcome); no answer model, no
  planning and no intake sees it. Any other message returns None and goes on as before; if the traveler paused memory
  earlier in this conversation, no suggestion is extracted for it (`lio_memory_paused`).
  A formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (#3019) gets one sentence for every command,
  "this account doesn't use Memory" (#3059): it cannot turn Memory on, so the other sentences would not be true.
* `program_line` runs after an ordinary answer's extraction, before it completes: at most one line, either "this
  wasn't saved" (3.2) or the one-time diet/mobility hint (3.3).

P-3 (#2643, CJ_LIO_MEMORY_MASK): a command answer completes here, so the worker's own records are never reached.
`respond` writes them itself before `completed`: which items the reply showed (`lio_memory_given`, only a list
answer that listed items) and what its text was built from (`lio_context_given`: no earlier original and no reply; the
earlier originals read for the pause are read by code only). A later answer context then withholds a list reply once
an item it listed is stopped, and no other command reply for that alone.

#3075 (safety first, 总控 1197/1201): a message about a crisis or an emergency - any lead kind of the new chain's gate
(`rules.about_safety`: `lio_safety_gate.recognise` and LEAD_KEYS) - is never answered here, even when its words are a
command (the change kind takes a second clause: "更新我的记忆，我被抢了"; before this the fixed memory sentence was all it
got). It is not carried out (nothing changed, stopped or paused), goes the ordinary way, gets no program line, and
nothing is extracted from it for a memory suggestion. What the ordinary way says about the crisis is not decided here.

Needs CJ_LIO_MEMORY_GUARD=on (as #2626 does): without the guard a health or religion item would be listed as saved, so
with the guard off nothing is taken here and every message goes the ordinary way.
"""
import json
import logging

from cj_message import lio_memory_commands as rules


_AUDIT = logging.getLogger('cj_usage.audit')


def _earlier(worker, binding, text):
    """This conversation's earlier originals (oldest first, read by the memory extraction itself, whatever planning
    the worker has), () when the extraction has no reader, or None when they cannot be read."""
    reader = getattr(getattr(worker, 'lio_memory', None), 'earlier_originals', None)
    if reader is None:
        return ()
    try:
        return tuple(reader(binding))
    except Exception as error:
        _AUDIT.info('LIO_MEMORY_COMMAND_HISTORY_UNREAD run_id=%s error=%s', binding.run_id, type(error).__name__)
        return None


def _log(binding, kind, outcome):
    _AUDIT.info('LIO_MEMORY_COMMAND run_id=%s kind=%s outcome=%s', binding.run_id, kind, outcome or 'none')


def respond(worker, binding, state, text, locale):
    """The completed state of a memory command answered by the program, or None (the message goes on as before)."""
    from cj_message.lio_plan_memory import guard_enabled
    # The words alone (safety=False): a command about a crisis or an emergency is taken out just below and logged.
    command = rules.classify(text, locale, safety=False)
    if not guard_enabled():
        # GUARD off: nothing is taken, and no earlier pause is applied either (the two stay consistent).
        if command is not None:
            _log(binding, command.kind, 'guard_off')
        return None
    if command is not None and rules.about_safety(text):
        # #3075: safety first. Not carried out and not answered here; no memory suggestion is extracted from it.
        # (An unreadable recogniser raises: the RUN fails rather than answering a crisis with a memory sentence.)
        _log(binding, command.kind, 'safety_deferred')
        worker.lio_no_memory_extract = binding.run_id
        command = None
    earlier = _earlier(worker, binding, text)
    worker.lio_memory_earlier = (binding.run_id, earlier)
    if command is None:
        if earlier is not None and not _pool_off(binding):
            acted = _chat_follow_up(worker, binding, text, locale, earlier)
            if acted is not None:
                if rules.paused(earlier):
                    worker.lio_memory_paused = binding.run_id
                return _finish_chat_action(worker, binding, state, acted, kind='chat_action')
        # An unreadable history may hide a pause: extract nothing (a missed suggestion costs a tap).
        if earlier is None or rules.paused(earlier):
            worker.lio_memory_paused = binding.run_id
        return None
    publish = None
    titles = ()
    outcome = None
    marker = False
    acted = None
    if _pool_off(binding):
        # #3059: a pool account (#3019) gets one sentence for every command; nothing is read, prepared or prompted.
        outcome = 'pool_off'
        sentence = rules.reply('pool', command.locale)
    elif (acted := _chat_action(worker, binding, command, text)) is not None:
        return _finish_chat_action(worker, binding, state, acted, kind=command.kind)
    elif command.kind == 'list':
        outcome, titles = _saved(worker, binding)
        sentence = _list_reply(command.locale, outcome, titles)
    elif command.kind == 'remember':
        outcome, publish = _remember(worker, binding, text)
        marker = outcome == 'not_granted'
        sentence = rules.reply('remember', command.locale, outcome)
    else:
        sentence = rules.reply(command.kind, command.locale)
    _log(binding, command.kind, outcome)
    state = worker._event(binding, state, 'text_delta', sentence)
    if marker:
        state = _consent_marker(worker, binding, state, text)
    state = _records(worker, binding, state, listed=bool(titles))
    state = worker._event(binding, state, 'completed')
    if publish is not None:
        publish()
    return state


def _chat_action(worker, binding, command, text):
    """#2667: a stop, change, or corroboration handled by chat actions, or None (switch off, or not taken)."""
    from .lio_memory_chat_actions import execute
    return execute(worker, binding, command, text)


def _chat_follow_up(worker, binding, text, locale, earlier):
    """#2667: a numbered candidate pick or notice-bar action reply, or None."""
    from .lio_memory_chat_actions import follow_up
    return follow_up(worker, binding, text, locale, earlier)


def _finish_chat_action(worker, binding, state, acted, *, kind):
    outcome = f'chat_action:{acted.status}:{acted.outcome}'
    _log(binding, kind, outcome)
    state = worker._event(binding, state, 'text_delta', acted.sentence)
    if acted.effect is not None:
        try:
            state = worker._event(binding, state, 'effect_committed', acted.effect)
        except Exception as error:
            from cj_agent.worker import _NEVER_SWALLOWED
            if isinstance(error, _NEVER_SWALLOWED):
                raise
            _AUDIT.info('LIO_MEMORY_CHAT_ACTION_EFFECT_UNAVAILABLE run_id=%s error=%s',
                        binding.run_id, type(error).__name__)
    state = _records(worker, binding, state, listed=acted.listed)
    return worker._event(binding, state, 'completed')


def _records(worker, binding, state, *, listed):
    """The P-3 records of a command answer (nothing unless CJ_LIO_MEMORY_MASK is on): `lio_memory_given` with the items
    a list answer showed (the guard's items, as `_saved` lists them), and `lio_context_given` saying whether the reply
    showed any item. A failure never touches the answer: that reply then keeps the rule before records."""
    from cj_agent.worker import _NEVER_SWALLOWED
    from cj_memory.given import given_effect, mask_enabled
    if not mask_enabled():
        return state
    run = getattr(worker, 'memory_run', None)
    if listed:
        partial = False
        try:
            from cj_memory.given import INCOMPLETE_EFFECT, split_effects
            from cj_message.lio_plan_memory import kept_item
            record = given_effect(run, keep=kept_item)
            if record is not None:
                for index, chunk in enumerate(split_effects(record)):
                    try:
                        state = worker._event(binding, state, 'effect_committed', chunk)
                    except _NEVER_SWALLOWED:
                        raise
                    except Exception as error:
                        if index:
                            partial = True
                            state = worker._event(binding, state, 'effect_committed', INCOMPLETE_EFFECT)
                            _AUDIT.warning('LIO_MEMORY_GIVEN_PARTIAL run_id=%s chunk=%d error=%s',
                                           binding.run_id, index, type(error).__name__)
                            break
                        raise
        except _NEVER_SWALLOWED:
            raise
        except Exception as error:
            if partial:
                raise
            _AUDIT.info('LIO_MEMORY_GIVEN_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
    partial = False
    try:
        from cj_message.lio_context_given import incomplete_effect, split_effects, take
        # `memory`: whether this reply showed Memory items. Only a list answer did; without its given record (above
        # failed or unreadable) the reply keeps the rule before records.
        record = take(binding.run_id, memory=listed)
        if record is not None:
            for index, chunk in enumerate(split_effects(record)):
                try:
                    state = worker._event(binding, state, 'effect_committed', chunk)
                except _NEVER_SWALLOWED:
                    raise
                except Exception as error:
                    if index:
                        partial = True
                        state = worker._event(binding, state, 'effect_committed', incomplete_effect(record))
                        _AUDIT.warning('LIO_CONTEXT_GIVEN_PARTIAL run_id=%s chunk=%d error=%s',
                                       binding.run_id, index, type(error).__name__)
                        break
                    raise
    except _NEVER_SWALLOWED:
        raise
    except Exception as error:
        if partial:
            raise
        _AUDIT.info('LIO_CONTEXT_GIVEN_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
    return state


def _pool_off(binding):
    """#3059: True for a formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (#3019); off, nothing is read.
    The same check as `lio_plan_memory._consent_state` makes, so the two never disagree."""
    from cj_message.lio_plan_memory import _pool_memory_off
    return _pool_memory_off(binding)


def _consent_state(worker, binding):
    from cj_message.lio_plan_memory import _consent_state as read
    return read(worker, binding)


def _list_reply(locale, outcome, titles):
    if outcome == 'truncated':
        return ("I can't show the full list right now. Please check the Memory page." if locale == 'en'
                else '我现在没法列出完整的偏好，请到「记忆」页查看。')
    if outcome == 'partial':
        head = 'I can only show some of your saved preferences right now:' if locale == 'en' else '我现在只能列出部分已保存的偏好：'
        return '\n'.join((head, *('- ' + title for title in titles), rules._MEMORY_PAGE[locale]))
    # #2626 C3: the answer must not reveal even the presence of a guarded item.
    return rules.reply('list', locale, 'empty' if outcome == 'guarded' else outcome, titles)


def _saved(worker, binding):
    """List only guarded payload titles. The same RUN's snapshot also covers slots and bytes omitted by selection."""
    from cj_message.lio_plan_memory import MEMORY_PREFIX, _is_memory, _unreadable, kept_item, shape
    consent = _consent_state(worker, binding)
    if consent is False:
        return 'not_granted', ()
    run = getattr(worker, 'memory_run', None)
    if consent is None or run is None:
        return 'unreadable', ()
    try:
        raw = run.messages('')
        if _unreadable(raw):  # shape silently removes unreadable envelopes as well as sensitive items.
            return 'unreadable', ()
        messages, _ = shape(raw, True)
        titles = tuple(_title(item) for message in messages if _is_memory(message)
                       for item in json.loads(message['content'][len(MEMORY_PREFIX):])['items'])
        current = run.snapshot.items
        if not current:
            # A fence-only capture has no snapshot items. A byte cut retains the complete snapshot (#2721).
            return ('unreadable' if run.memory_unavailable else 'empty'), ()
        # Compare only counts after the same guard. Never derive a title from the snapshot.
        if len(titles) < len(current) and len(titles) < sum(kept_item(item.command) for item in current):
            return ('partial' if titles else 'truncated'), titles
        return ('saved' if titles else 'guarded'), titles
    except Exception as error:
        _AUDIT.info('LIO_MEMORY_COMMAND_LIST_UNREAD run_id=%s error=%s', binding.run_id, type(error).__name__)
        return 'unreadable', ()


def _title(item):
    from types import SimpleNamespace
    from cj_memory.title_projection import derive_title
    text = ' '.join(str(item['text']).split())
    try:
        title = derive_title(SimpleNamespace(kind=item.get('kind', 'preference'), text=text, slot=item.get('slot')))
    except Exception:
        title = None
    return title or text


def _remember(worker, binding, text):
    """`(outcome, publish)` for a remember command: 'not_granted', 'sensitive', 'candidate' or 'not_saved'."""
    from cj_api.lio_memory_preferences import sensitive
    consent = _consent_state(worker, binding)
    if consent is False:
        return 'not_granted', None
    if sensitive(text):
        # M-2: health and faith never become a suggestion; nothing is prepared or called.
        return 'sensitive', None
    if getattr(worker, 'lio_no_memory_extract', None) == binding.run_id:
        # #3089 step 1: a message the reviewed lines lead (coordinator 1270) gives no suggestion either.
        return 'not_saved', None
    lio_memory = worker.lio_memory
    reader = getattr(lio_memory, 'extract_outcome', None)
    if reader is None:
        return 'not_saved', lio_memory.extract(worker, binding)
    publish, outcome = reader(worker, binding)
    if outcome == 'candidate' and publish is not None:
        return 'candidate', publish
    return 'not_saved', publish


def _consent_marker(worker, binding, state, text):
    """#1999's "turn memory on?" marker for a remember command while memory is off; a failure never touches the reply."""
    prompt = getattr(worker.lio_memory, 'consent_prompt', None)
    if prompt is None:
        return state
    try:
        marker = prompt(binding, text)
        if marker is not None:
            state = worker._event(binding, state, 'effect_committed', marker)
    except Exception as error:
        from cj_agent.worker import _NEVER_SWALLOWED
        if isinstance(error, _NEVER_SWALLOWED):
            raise
        _AUDIT.info('LIO_MEMORY_PROMPT_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
    return state


def program_line(worker, binding, text, locale, outcome):
    """The one line an ordinary answer gets before it completes, or None: 3.2's "not saved" note first, else 3.3's
    hint. `outcome` is this turn's extraction outcome (None when extraction did not run)."""
    from cj_message.lio_plan_memory import guard_enabled
    if not guard_enabled():
        return None
    if rules.about_safety(text):
        # #3075: an answer about a crisis or an emergency gets no memory line.
        return None
    if outcome == 'not_granted':
        from cj_api.lio_memory_gate import has_preference_cue
        outcome = 'not_granted_cue' if has_preference_cue(text) else outcome
    note = rules.unsaved_note(text, locale, outcome)
    if note is not None:
        _AUDIT.info('LIO_MEMORY_NOTE run_id=%s kind=unsaved outcome=%s', binding.run_id, outcome or 'none')
        return note
    seen = getattr(worker, 'lio_memory_earlier', None)
    earlier = seen[1] if seen is not None and seen[0] == binding.run_id else None
    if earlier is None:
        # Without this conversation's earlier words the hint could repeat: leave it out.
        return None
    hint = rules.constraint_hint(text, locale, earlier)
    if hint is not None:
        _AUDIT.info('LIO_MEMORY_NOTE run_id=%s kind=hint', binding.run_id)
    return hint
