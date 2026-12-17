"""#2667 (R-1c, CJ_LIO_MEMORY_CHAT_ACTIONS, off by default): "stop using" and "change" a saved preference, done for real
from chat.

Only reached from `lio_memory_command_run.respond`, so only with CJ_LIO_MEMORY_COMMANDS and CJ_LIO_MEMORY_GUARD on, for a
message that is already a `forget` or `change` command and is not about a crisis. What is taken here is narrower still:
- stop: the whole message says stop using / 别再用 / 停用 and names one slot word. Delete, forget, erase, clear words are
  never taken: deleting stays on the Memory page, behind its own confirmation.
- change: the whole message names one slot word and gives a new statement that the pilot rule would accept, whole, as
  exactly one statement of that slot.

One transaction, under the request's own guarded Memory binding: the scope row is locked, the active long-term items of
the named slot that the guard may show are counted (a guarded item is as if it were not there, #2626 C3), and the
existing management action (pause or typed edit) is applied only when there is exactly one. None or several: nothing is
written, and several are listed by their text only while Memory consent is on. The action id is derived from the RUN, so
the same RUN asking again gets the stored receipt. After a write the RUN's Memory snapshot is taken again, so the answer
completes against what is stored now. What the traveller is told comes from the result; nothing here logs their words.
"""
from hashlib import sha256
import logging
import os
import re

SWITCH = 'CJ_LIO_MEMORY_CHAT_ACTIONS'
_AUDIT = logging.getLogger('cj_usage.audit')


def enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        _AUDIT.warning('LIO_MEMORY_CHAT_ACTIONS_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


_SLOTS_ZH = {'节奏': ('travel.pace',), '预算': ('travel.budget',), '兴趣': ('travel.interests',),
             '口味': ('diet.taste', 'diet.spicy'), '住宿': ('lodging.style',), '酒店': ('lodging.style',)}
_SLOTS_EN = {'pace': ('travel.pace',), 'budget': ('travel.budget',), 'interest': ('travel.interests',),
             'interests': ('travel.interests',), 'food': ('diet.taste', 'diet.spicy'), 'spice': ('diet.spicy',),
             'lodging': ('lodging.style',), 'hotel': ('lodging.style',)}
_ZH = '(?P<slot>' + '|'.join(_SLOTS_ZH) + ')'
_EN = '(?P<slot>' + '|'.join(sorted(_SLOTS_EN, key=len, reverse=True)) + ')'
_LIO_ZH, _LIO_EN = r'(?:lio[，,\s]*)?', r'(?:(?:hey |hi )?lio[,\s]+)?'
_ASK_ZH, _ASK_EN = r'(?:请|麻烦)?(?:你)?(?:帮我)?', r'(?:please[,\s]+|can you |could you )?'
_NOUN_ZH = r'(?:方面)?(?:的)?(?:偏好|习惯|喜好|记忆)'
_NOUN_EN = r' (?:preferences?|memory|style|tastes?|level)'
_STOP = (
    re.compile(_LIO_ZH + _ASK_ZH + r'(?:以后)?(?:停用|别再用|不要再用|别再参考|不要再参考)(?:掉)?(?:我的?)?' + _ZH + _NOUN_ZH
               + r'(?:了|吧)?[。！!～~\s]*', re.I),
    re.compile(_LIO_ZH + _ASK_ZH + r'把(?:我的?)?' + _ZH + _NOUN_ZH + r'停用(?:掉)?(?:了|吧)?[。！!～~\s]*', re.I),
    re.compile(_LIO_EN + _ASK_EN + r"(?:stop using|don't use|do not use) my (?:saved )?" + _EN + _NOUN_EN + r'[.!\s]*', re.I),
)
_CHANGE = (
    re.compile(_LIO_ZH + _ASK_ZH + r'把(?:我的?)?' + _ZH + _NOUN_ZH + r'(?:改成|改为|换成|更新为|设为)[：:，,\s]*(?P<new>.+)', re.I),
    re.compile(_LIO_EN + _ASK_EN + r'(?:change|update|set) my (?:saved )?' + _EN + _NOUN_EN + r' to[:,\s]+(?P<new>.+)', re.I),
)


def parse(kind, text):
    """`(operation, slots, new_text)` for a message this module may act on, else None. `operation` is pause or edit."""
    if type(text) is not str:
        return None
    text = text.strip()
    if kind == 'forget':
        for pattern in _STOP:
            match = pattern.fullmatch(text)
            if match:
                word = match['slot'].casefold()
                return 'pause', _SLOTS_ZH.get(word) or _SLOTS_EN[word], None
    elif kind == 'change':
        for pattern in _CHANGE:
            match = pattern.fullmatch(text)
            if match:
                from .lio_memory_preferences import _REMEMBER, sensitive, stated_slots
                word = match['slot'].casefold()
                slots = _SLOTS_ZH.get(word) or _SLOTS_EN[word]
                new = _REMEMBER.sub('', match['new'].strip().strip('“”"「」')).rstrip('。.!！～~ ')
                stated = stated_slots(new) if new and not sensitive(new) else ()
                if len(stated) == 1 and stated[0] in slots:
                    return 'edit', (stated[0],), new
    return None


REPLIES = {
    'stopped': {'zh': '好，这条偏好我停用了，之后不会再用它。想恢复或删除，可以到「记忆」页。',
                'en': "Done. I've turned that preference off and won't use it from now on. You can turn it back on or delete it on the Memory page."},
    'changed': {'zh': '好，这条偏好已经改成你刚说的了，下一句起就按新的来。',
                'en': "Done. That preference now says what you just told me, and I'll go by it from your next message."},
    'none': {'zh': '这一类我目前没有正在用的偏好，所以没有改动任何东西。可以到「记忆」页看看。',
             'en': "I'm not using any saved preference of that kind right now, so nothing was changed. You can check the Memory page."},
    'several': {'zh': '这一类你保存了不止一条，我不确定你指哪一条，所以都没动。请到「记忆」页选那一条来改：',
                'en': "You have more than one saved preference of that kind, and I don't want to guess, so nothing was changed. Please pick the one on the Memory page:"},
    'failed': {'zh': '这次没改成，这条还是原来的样子。请稍后再试，或者到「记忆」页操作。',
               'en': "That didn't go through, and the preference is as it was. Please try again later, or do it on the Memory page."},
    'unknown': {'zh': '我不确定这次改成了没有。请到「记忆」页看一眼再决定要不要再来一次。',
                'en': "I can't tell whether that went through. Please check the Memory page before trying again."},
}


def _apply(worker, binding, operation, slots, new):
    """`(outcome, titles)`; outcome is a key of REPLIES."""
    from cj_memory.domain import CommitUnknown, Conflict, InvalidInput, Unavailable
    from cj_memory.typed import packed
    from cj_memory_management.service import apply_in_transaction, query_in_transaction
    from cj_memory_management.typed import VERSION, parse_action
    from cj_message.lio_plan_memory import kept_item
    host = worker.lio_memory
    candidates = host.candidates
    token = host.credential()
    action_id = 'lio-chat:' + sha256(binding.run_id.encode('utf-8')).hexdigest()
    done = 'stopped' if operation == 'pause' else 'changed'
    reached = []

    def work(context):
        repository, principal, guard = candidates.collection._binding(context, token)
        if repository.scope != binding.scope:
            raise Unavailable('memory binding differs from the RUN')
        with repository.transaction() as memory:
            memory.lock_scope()
            if query_in_transaction(memory, action_id) is not None:
                return done, ()
            items = [item for item in memory.effective('self', None)
                     if item.command.extent == 'long_term' and item.command.slot in slots]
            visible = [item for item in items if kept_item(item.command)]
            if not visible:
                return 'none', ()
            if len(visible) > 1:
                return 'several', tuple(' '.join(item.command.text.split()) for item in visible)
            item, = visible
            value = dict(version=VERSION, action_id=action_id, operation=operation, item_id=item.command.item_id,
                         expected_version=item.version, expected_source_version=item.command.source_version)
            policy = None
            if operation == 'edit':
                value.update(text=new, context=None)
                _, policy, _ = candidates.collection.resolve_collection(principal)
            action = parse_action(packed(value))
            guard('lio_chat_memory_action')
            apply_in_transaction(memory, action, policy, before_change=lambda _: guard('lio_chat_memory_change'))
            guard('lio_chat_memory_commit')
            reached.append(True)  # only the commit is left
        return done, ()

    try:
        return host._owned(token, work)
    except CommitUnknown:
        return ('unknown' if reached else 'failed'), ()
    except (Conflict, Unavailable, InvalidInput) as error:
        _AUDIT.info('LIO_MEMORY_CHAT_ACTION_REFUSED run_id=%s error=%s', binding.run_id, type(error).__name__)
        return ('unknown' if reached else 'failed'), ()
    except Exception as error:
        from cj_agent.worker import _NEVER_SWALLOWED
        if isinstance(error, _NEVER_SWALLOWED):
            raise
        _AUDIT.info('LIO_MEMORY_CHAT_ACTION_FAILED run_id=%s error=%s', binding.run_id, type(error).__name__)
        return ('unknown' if reached else 'failed'), ()


def handle(worker, binding, command, text):
    """`(sentence, listed)` when this command was taken here, else None (R-0's fixed sentence then stands)."""
    if not enabled() or command.kind not in ('forget', 'change'):
        return None
    parsed = parse(command.kind, text)
    if parsed is None or getattr(worker.lio_memory, 'candidates', None) is None or worker.memory is None:
        return None
    operation, slots, new = parsed
    if operation == 'edit':
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            return None  # nothing new is stored without consent; stopping stays possible
    outcome, titles = _apply(worker, binding, operation, slots, new)
    if titles:
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            titles = ()  # Memory is off or unreadable: say there are several, show none of their words
    _AUDIT.info('LIO_MEMORY_CHAT_ACTION run_id=%s operation=%s outcome=%s', binding.run_id, operation, outcome)
    if outcome in ('stopped', 'changed', 'unknown'):
        worker.memory_run = (worker.history_adapter.capture(binding) if worker.memory_history
                             else worker.memory.capture(binding))
    sentence = REPLIES[outcome][command.locale]
    if outcome == 'several':
        sentence = '\n'.join((sentence, *('- ' + title for title in titles)))
    return sentence, bool(titles)
