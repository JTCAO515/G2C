"""#2667 (R-1c, CJ_LIO_MEMORY_CHAT_ACTIONS, off by default): "stop using" and "change" a saved preference, done for real
from chat, with the four result states kept distinct, candidate disambiguation (never guess), duplicate corroboration
counting, and notice-bar action handling (`[改] [撤销] [以后都这样]`).

Only reached from `lio_memory_command_run.respond`, so only with CJ_LIO_MEMORY_COMMANDS and CJ_LIO_MEMORY_GUARD on, for a
message that is already a `forget`, `change`, or `remember` (corroboration-only) command — or a follow-up pick / notice
action right after a chat action — and is not about a crisis. What is taken here is narrow:
- stop: the whole message says stop using / 别再用 / 停用 and names one slot word. Delete, forget, erase, clear words are
  never taken: deleting stays on the Memory page, behind its own confirmation.
- change: the whole message names one slot word and gives a new statement that the pilot rule would accept, whole, as
  exactly one statement of that slot (or free text for `other`, which is never replaced automatically — existing items
  are listed for the traveller to pick on the Memory page).
- remember (corroboration only): when a single supported preference already exists with the same canonical value, count
  it as corroborated instead of creating a duplicate candidate; otherwise fall through to R-0 unchanged.
- follow-up: explicit numbered pick after a `several` disambiguation list (`选第N条` / `pick N`), or a notice-bar action
  (`[改]`, `[撤销]`, `[以后都这样]`).

One transaction, under the request's own guarded Memory binding: the scope row is locked, the active long-term items of
the named slot that the guard may show are counted (a guarded item is as if it were not there, #2626 C3), and the
existing management action (pause, resume, or typed edit) is applied only when unambiguous. Single-value slots take the
latest value; multi-value slots (`travel.interests`) append when the pilot rule can hold the merged value; `other`
free text is never auto-replaced. None with a guarded-visible `withdrawn` item in `cj_memory_erasure_manifest` reports
`cleaning` (stopped, cleanup in progress). Same slot + same canonical value reports `corroborated` without writing.
Every outcome maps cleanly to one of four canonical statuses: `submitted_unknown`, `completed`, `failed`,
`stopped_cleaning`. The action id is derived from the RUN, so the same RUN asking again gets the stored receipt.
After a write the RUN's Memory snapshot is taken again. What the traveller is told comes from the result; nothing in
logs or `effect_committed` records holds traveller words or plaintext item ids.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import logging
import os
import re

SWITCH = 'CJ_LIO_MEMORY_CHAT_ACTIONS'
ACTION_EFFECT = 'lio_memory_chat_action:'
_AUDIT = logging.getLogger('cj_usage.audit')

# The four canonical result states required by #2667 (plan section 9).
STATUS_UNKNOWN = 'submitted_unknown'
STATUS_COMPLETED = 'completed'
STATUS_FAILED = 'failed'
STATUS_CLEANING = 'stopped_cleaning'
FOUR_STATUSES = frozenset({STATUS_UNKNOWN, STATUS_COMPLETED, STATUS_FAILED, STATUS_CLEANING})

SINGLE_VALUE_SLOTS = frozenset({'travel.pace', 'travel.budget', 'diet.spicy', 'diet.taste', 'lodging.style',
                                'quiet.entrance'})
MULTI_VALUE_SLOTS = frozenset({'travel.interests'})
FREE_TEXT_SLOTS = frozenset({'other'})

NOTICE_EDIT_UNDO_KEEP = ('edit', 'undo', 'keep_long_term')
NOTICE_UNDO = ('undo',)


@dataclass(frozen=True)
class ChatActionResult:
    sentence: str
    listed: bool
    operation: str
    outcome: str
    status: str
    action_id: str
    corroborations: int = 0
    notice: tuple = ()
    effect: str | None = None


def enabled():
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        _AUDIT.warning('LIO_MEMORY_CHAT_ACTIONS_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


_SLOTS_ZH = {
    '节奏': ('travel.pace',),
    '预算': ('travel.budget',),
    '兴趣': ('travel.interests',),
    '口味': ('diet.taste', 'diet.spicy'),
    '住宿': ('lodging.style',),
    '酒店': ('lodging.style',),
    '入口': ('quiet.entrance',),
    '游览': ('travel.pace', 'travel.interests', 'quiet.entrance'),
    '旅行': ('travel.pace', 'travel.budget', 'travel.interests', 'lodging.style', 'quiet.entrance'),
    '出行': ('travel.pace', 'travel.budget', 'travel.interests', 'lodging.style', 'quiet.entrance'),
    '其他': ('other',),
}
_SLOTS_EN = {
    'pace': ('travel.pace',),
    'budget': ('travel.budget',),
    'interest': ('travel.interests',),
    'interests': ('travel.interests',),
    'food': ('diet.taste', 'diet.spicy'),
    'spice': ('diet.spicy',),
    'lodging': ('lodging.style',),
    'hotel': ('lodging.style',),
    'entrance': ('quiet.entrance',),
    'travel': ('travel.pace', 'travel.budget', 'travel.interests', 'lodging.style', 'quiet.entrance'),
    'other': ('other',),
}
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
_PICK_ZH = re.compile(
    _LIO_ZH + r'(?:请|麻烦)?(?:我)?(?:选|选择|挑|用|指|要|停用|改)?(?:的是)?第?\s*'
    r'(?P<num>[1-9]\d*|一|二|两|三|四|五|六|七|八|九|十)\s*(?:条|个|项)[。！!～~\s]*', re.I)
_PICK_EN = re.compile(
    _LIO_EN + r'(?:please[,\s]+)?(?:pick|choose|select|use|option|number|item|#)\s*#?(?P<num>[1-9]\d*)[.!\s]*', re.I)
_UNDO_ZH = re.compile(
    _LIO_ZH + r'(?:请)?(?:撤销|撤回|取消刚才的?(?:改动|修改|操作|停用)?|恢复刚才(?:停用)?的?)[。！!～~\s]*', re.I)
_UNDO_EN = re.compile(_LIO_EN + r'(?:please[,\s]+)?(?:undo|revert|cancel that change|undo that)[.!\s]*', re.I)
_KEEP_ZH = re.compile(_LIO_ZH + r'(?:以后都这样|以后也这样|一直这样|设为长期|长期保留)[。！!～~\s]*', re.I)
_KEEP_EN = re.compile(
    _LIO_EN + r'(?:please[,\s]+)?(?:keep (?:this )?(?:always|long[- ]term)|always keep this|apply to all future trips)[.!\s]*',
    re.I)
_EDIT_PROMPT_ZH = re.compile(_LIO_ZH + r'(?:改|修改|改一下)[。！!～~\s]*', re.I)
_EDIT_PROMPT_EN = re.compile(_LIO_EN + r'(?:edit|change it)[.!\s]*', re.I)
_ZH_NUMS = {'一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
_HAN = re.compile(r'[㐀-鿿]')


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
                if not new or sensitive(new):
                    return None
                if slots == ('other',):
                    return 'edit', ('other',), new
                stated = stated_slots(new)
                if len(stated) == 1 and stated[0] in slots:
                    return 'edit', (stated[0],), new
    return None


def _parse_remember_single(text):
    """`(slot, statement)` when a `remember` message is one supported preference statement, else None."""
    if type(text) is not str:
        return None
    from .lio_memory_preferences import _REMEMBER, sensitive, stated_slots
    body = _REMEMBER.sub('', text.strip()).strip('“”"「」').rstrip('。.!！～~ ')
    if not body or sensitive(body):
        return None
    stated = stated_slots(body)
    if len(stated) != 1:
        return None
    return stated[0], body


def parse_follow_up(text):
    """`(kind, value)` for a candidate pick or notice-bar action reply, else None."""
    if type(text) is not str:
        return None
    text = text.strip()
    if not text or len(text) > 120 or '\n' in text:
        return None
    for pattern in (_PICK_ZH, _PICK_EN):
        match = pattern.fullmatch(text)
        if match:
            raw = match['num']
            return 'pick', (_ZH_NUMS[raw] if raw in _ZH_NUMS else int(raw))
    if _UNDO_ZH.fullmatch(text) or _UNDO_EN.fullmatch(text):
        return 'undo', None
    if _KEEP_ZH.fullmatch(text) or _KEEP_EN.fullmatch(text):
        return 'keep_long_term', None
    if _EDIT_PROMPT_ZH.fullmatch(text) or _EDIT_PROMPT_EN.fullmatch(text):
        return 'prompt_edit', None
    return None


REPLIES = {
    'stopped': {'zh': '好，这条偏好我停用了，之后不会再用它。想恢复或删除，可以到「记忆」页。\n[撤销]',
                'en': "Done. I've turned that preference off and won't use it from now on. You can turn it back on or delete it on the Memory page.\n[Undo]"},
    'changed': {'zh': '好，这条偏好已经改成你刚说的了，下一句起就按新的来。\n[改] [撤销] [以后都这样]',
                'en': "Done. That preference now says what you just told me, and I'll go by it from your next message.\n[Edit] [Undo] [Keep always]"},
    'appended': {'zh': '好，这条偏好已经追加到你原来的偏好了，下一句起会一起用。\n[改] [撤销] [以后都这样]',
                 'en': "Done. That preference now includes both, and I'll go by them from your next message.\n[Edit] [Undo] [Keep always]"},
    'corroborated': {'zh': '这条偏好本来就在，这次算又印证了一次，没有重复改动。\n[改] [撤销] [以后都这样]',
                     'en': "That preference is already in place with the same value; I counted this as another confirmation without changing it.\n[Edit] [Undo] [Keep always]"},
    'kept_long_term': {'zh': '这条已经是长期偏好了，以后的对话都会沿用。',
                       'en': "That preference is already kept long-term, so future chats will continue to use it."},
    'undone': {'zh': '好，刚才那次改动已经撤销了。',
               'en': "Done. That last change has been undone."},
    'undone_corroboration': {'zh': '这次只是又印证了一次，没有改动原有偏好。如果想停用或删除，请说停用或到「记忆」页操作。',
                             'en': "That turn only counted as another confirmation, so nothing was changed. To stop or delete the preference, say stop using it or go to the Memory page."},
    'stale': {'zh': '这条偏好之后又变动过，为了不覆盖新的内容，这次没有撤销。请到「记忆」页查看。',
              'en': "That preference changed again after that, so I didn't undo it to avoid overwriting newer settings. Please check the Memory page."},
    'prompt_edit': {'zh': '请直接告诉我你要改成什么，例如「把我的住宿偏好改成我喜欢精品酒店」。',
                    'en': "Tell me what you'd like to change it to, for example: \"change my hotel preference to I prefer boutique hotels\"."},
    'none': {'zh': '这一类我目前没有正在用的偏好，所以没有改动任何东西。可以到「记忆」页看看。',
             'en': "I'm not using any saved preference of that kind right now, so nothing was changed. You can check the Memory page."},
    'several': {'zh': '这一类你保存了不止一条，我不确定你指哪一条，所以都没动。请回复编号（例如「选第1条」），或到「记忆」页选那一条：',
                'en': "You have more than one saved preference of that kind, and I don't want to guess, so nothing was changed. Reply with a number (for example, \"pick 1\") or choose on the Memory page:"},
    'several_hidden': {'zh': '这一类你保存了不止一条，我不确定你指哪一条，所以都没动。请到「记忆」页选那一条来改。',
                       'en': "You have more than one saved preference of that kind, and I don't want to guess, so nothing was changed. Please pick the one on the Memory page."},
    'several_free_text': {'zh': '「其他」类的自由文字不会自动取代，以免误改你的意思。请到「记忆」页选那一条来改：',
                          'en': "Free-text preferences under Other are never replaced automatically. Please pick the one you want to change on the Memory page:"},
    'several_free_text_hidden': {'zh': '「其他」类的自由文字不会自动取代，以免误改你的意思。请到「记忆」页查看。',
                                 'en': "Free-text preferences under Other are never replaced automatically. Please check the Memory page."},
    'multi_full': {'zh': '这一类目前最多保留两条，为了不覆盖原有的，这次没有改动。请到「记忆」页调整：',
                   'en': "Up to two entries can be saved here, and I won't overwrite what you already have. Please update them on the Memory page:"},
    'multi_full_hidden': {'zh': '这一类目前最多保留两条，为了不覆盖原有的，这次没有改动。请到「记忆」页调整。',
                          'en': "Up to two entries can be saved here, and I won't overwrite what you already have. Please update them on the Memory page."},
    'bad_pick': {'zh': '这个编号不在刚才的列表里，所以没有改动任何东西。请确认编号后再试，或到「记忆」页操作。',
                 'en': "That number isn't in the list, so nothing was changed. Please check the number or do it on the Memory page."},
    'failed': {'zh': '这次没改成，这条还是原来的样子。请稍后再试，或者到「记忆」页操作。',
               'en': "That didn't go through, and the preference is as it was. Please try again later, or do it on the Memory page."},
    'unknown': {'zh': '我不确定这次改成了没有。请到「记忆」页看一眼再决定要不要再来一次。',
                'en': "I can't tell whether that went through. Please check the Memory page before trying again."},
    'cleaning': {'zh': '已停止使用，存储的副本正在清理；备份里的副本会在保留期满后消失；已经发给模型的请求无法撤回。',
                 'en': "Stopped. Stored copies are being cleaned up; copies in backups will expire after the retention period. Requests already sent to the model can't be recalled."},
}

OUTCOME_STATUS = {
    'stopped': STATUS_COMPLETED,
    'changed': STATUS_COMPLETED,
    'appended': STATUS_COMPLETED,
    'corroborated': STATUS_COMPLETED,
    'kept_long_term': STATUS_COMPLETED,
    'undone': STATUS_COMPLETED,
    'undone_corroboration': STATUS_COMPLETED,
    'prompt_edit': STATUS_COMPLETED,
    'none': STATUS_COMPLETED,
    'several': STATUS_COMPLETED,
    'several_hidden': STATUS_COMPLETED,
    'several_free_text': STATUS_COMPLETED,
    'several_free_text_hidden': STATUS_COMPLETED,
    'multi_full': STATUS_COMPLETED,
    'multi_full_hidden': STATUS_COMPLETED,
    'bad_pick': STATUS_COMPLETED,
    'stale': STATUS_FAILED,
    'failed': STATUS_FAILED,
    'unknown': STATUS_UNKNOWN,
    'cleaning': STATUS_CLEANING,
}


def _action_id(run_id):
    return 'lio-chat:' + sha256(run_id.encode('utf-8')).hexdigest()


def _item_sha(item_id):
    from cj_memory.given import item_digest
    return item_digest(item_id)


def _canonical_value(slot, text):
    from .lio_memory_preferences import _FORMS, _value
    if type(text) is not str:
        return None
    form = _FORMS.get(slot)
    if form is not None:
        value = _value(form, text)
        if value is not None:
            value = value.removeprefix('住')
            if slot == 'lodging.style':
                value = value.replace('的酒店', '酒店').replace('的住宿', '住宿')
                for prefix in ('to stay at ', 'to stay in ', 'staying at ', 'staying in '):
                    value = value.removeprefix(prefix)
                if value.endswith(' hotels'):
                    value = value[:-1]
            return value
    return ' '.join(text.casefold().split()).rstrip('.。!！')


def _interest_parts(text):
    from .lio_memory_preferences import _FORMS, _value
    value = _value(_FORMS['travel.interests'], text)
    if value is None:
        return None
    if _HAN.search(value):
        return tuple(part.strip() for part in re.split(r'[和、]', value) if part.strip())
    return tuple(part.strip() for part in re.split(r'\s+and\s+', value, flags=re.I) if part.strip())


def _same_value(slot, existing_text, new_text):
    if slot in MULTI_VALUE_SLOTS:
        old_parts = _interest_parts(existing_text)
        new_parts = _interest_parts(new_text)
        if old_parts and new_parts:
            return set(new_parts) <= set(old_parts)
    old = _canonical_value(slot, existing_text)
    new = _canonical_value(slot, new_text)
    return old is not None and new is not None and old == new


def _merge_multi_value(slot, existing_text, new_text):
    """Merged statement for a multi-value slot when the pilot grammar can hold it, else None."""
    if slot != 'travel.interests':
        return None
    from .lio_memory_preferences import _FORMS, _value, sensitive
    old_parts = _interest_parts(existing_text)
    new_parts = _interest_parts(new_text)
    if not old_parts or not new_parts:
        return None
    combined = list(old_parts)
    for part in new_parts:
        if part not in combined:
            combined.append(part)
    if len(combined) > 2:
        return None
    merged = ('我喜欢' + '和'.join(combined)) if _HAN.search(''.join(combined)) else ('I prefer ' + ' and '.join(combined))
    if sensitive(merged) or _value(_FORMS['travel.interests'], merged) is None:
        return None
    return merged


def _corroborated_sentence(locale, count):
    if count <= 1:
        return REPLIES['corroborated'][locale]
    if locale == 'en':
        return (f"That preference is already in place with the same value; I counted this as confirmation #{count} "
                "without changing it.\n[Edit] [Undo] [Keep always]")
    return f'这条偏好本来就在，这次算又印证了一次（共印证了 {count} 次），没有重复改动。\n[改] [撤销] [以后都这样]'


def _encode_effect(*, action_id, operation, outcome, status, item_sha256=None, candidates=(), pending_op=None,
                   corroborations=0, notice=(), ref_action_id=None, ref_outcome=None):
    value = dict(
        version=1,
        action_id=action_id,
        operation=operation,
        outcome=outcome,
        status=status,
        item_sha256=item_sha256,
        candidates=list(candidates),
        pending_op=pending_op,
        corroborations=corroborations,
        notice=list(notice),
        ref_action_id=ref_action_id,
        ref_outcome=ref_outcome,
    )
    return ACTION_EFFECT + json.dumps(value, separators=(',', ':'), sort_keys=True)


def parse_effect(value):
    try:
        if type(value) is not str or not value.startswith(ACTION_EFFECT):
            return None
        record = json.loads(value.removeprefix(ACTION_EFFECT))
        if type(record) is not dict or record.get('version') != 1 or record.get('status') not in FOUR_STATUSES:
            return None
        return record
    except Exception:
        return None


def _prior_corroborations(host, binding, target_sha):
    """Prior corroboration count for `target_sha` from `cj_run_event`, excluding this RUN (outside memory lock)."""
    database = getattr(host, 'database', None)
    if database is None or not target_sha:
        return 0
    try:
        with database.connect(binding.scope) as db:
            rows = db.execute(
                "SELECT run_id,value FROM cj_run_event WHERE scope=%s AND kind='effect_committed' "
                "AND starts_with(value,%s) ORDER BY run_id,sequence",
                (binding.scope, ACTION_EFFECT),
            ).fetchall()
    except Exception as error:
        _AUDIT.info('LIO_MEMORY_CHAT_ACTION_COUNT_UNREAD run_id=%s error=%s', binding.run_id, type(error).__name__)
        return 0
    count = 0
    for run_id, raw in rows:
        if run_id == binding.run_id:
            continue
        parsed = parse_effect(raw)
        if parsed is not None and parsed.get('outcome') == 'corroborated' and parsed.get('item_sha256') == target_sha:
            count += 1
    return count


def _latest_action_event(host, binding):
    """`(message_sequence, parsed_effect)` for the latest chat action in this conversation before this message."""
    database = getattr(host, 'database', None)
    if database is None:
        return None
    try:
        with database.connect(binding.scope) as db:
            row = db.execute(
                "SELECT r.sequence,e.value FROM cj_message_receipt r "
                "JOIN cj_run_event e ON (e.scope,e.run_id)=(r.scope,r.run_id) "
                "WHERE r.scope=%s AND r.conversation_id=%s AND r.generation=%s AND r.sequence<%s "
                "AND e.kind='effect_committed' AND starts_with(e.value,%s) "
                "ORDER BY r.sequence DESC,e.sequence DESC LIMIT 1",
                (binding.scope, binding.conversation_id, binding.generation, binding.message_sequence, ACTION_EFFECT),
            ).fetchone()
    except Exception as error:
        _AUDIT.info('LIO_MEMORY_CHAT_ACTION_HISTORY_UNREAD run_id=%s error=%s', binding.run_id, type(error).__name__)
        return None
    if row is None:
        return None
    parsed = parse_effect(row[1])
    return (row[0], parsed) if parsed is not None else None


def _item_is_cleaning(memory, item_id):
    cur = getattr(memory, 'cur', None)
    if cur is None:
        return False
    cur.execute("SELECT to_regclass('cj_memory_erasure_manifest') IS NOT NULL")
    if not cur.fetchone()[0]:
        return False
    cur.execute(
        "SELECT 1 FROM cj_memory_item i "
        "JOIN cj_memory_erasure_manifest m ON (m.scope,m.item_id)=(i.scope,i.item_id) "
        "WHERE i.scope=%s AND i.item_id=%s AND i.status='withdrawn' LIMIT 1",
        (memory.scope, item_id),
    )
    return cur.fetchone() is not None


def _has_cleaning_item(memory, slots):
    cur = getattr(memory, 'cur', None)
    if cur is None:
        return False
    from cj_message.lio_plan_memory import kept_item
    cur.execute("SELECT to_regclass('cj_memory_erasure_manifest') IS NOT NULL")
    if not cur.fetchone()[0]:
        return False
    cur.execute(
        'SELECT ' + memory._columns('i.') +
        ' FROM cj_memory_item i '
        'JOIN cj_memory_erasure_manifest m ON (m.scope,m.item_id)=(i.scope,i.item_id) '
        "WHERE i.scope=%s AND i.subject='self' AND i.extent='long_term' AND i.status='withdrawn' "
        "AND to_jsonb(i)->>'command_schema' IS NULL AND i.slot=ANY(%s) ORDER BY i.item_id",
        (memory.scope, list(slots)),
    )
    for row in cur.fetchall():
        try:
            item = memory._item(row)
        except Exception:
            continue
        if kept_item(item.command):
            return True
    return False


def _find_by_digest(memory, target_sha, statuses):
    cur = getattr(memory, 'cur', None)
    if cur is None:
        return None
    cur.execute(
        'SELECT ' + memory._columns('i.') +
        ' FROM cj_memory_item i '
        "WHERE i.scope=%s AND i.subject='self' AND i.extent='long_term' AND i.status=ANY(%s) "
        "AND to_jsonb(i)->>'command_schema' IS NULL ORDER BY i.item_id",
        (memory.scope, list(statuses)),
    )
    for row in cur.fetchall():
        try:
            item = memory._item(row)
        except Exception:
            continue
        if _item_sha(item.command.item_id) == target_sha:
            return item
    return None


def _replay_outcome(memory, existing, done):
    from cj_message.lio_plan_memory import kept_item
    item = memory.detail(existing.item_id)
    if item is None or not kept_item(item.command):
        return 'none'
    if item.status == 'withdrawn' or existing.status == 'withdrawn':
        return 'cleaning' if (item.status == 'withdrawn' and _item_is_cleaning(memory, existing.item_id)) else 'stopped'
    if existing.status == 'disabled':
        return 'stopped'
    if done == 'changed' and item.command.slot in MULTI_VALUE_SLOTS:
        return 'appended'
    return done


def _apply_tx_action(memory, action_id, operation, item, new, candidates, principal, guard):
    from cj_memory.typed import packed
    from cj_memory_management.service import apply_in_transaction
    from cj_memory_management.typed import VERSION, parse_action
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


def _run_owned(binding, host, work, reached):
    from cj_memory.domain import CommitUnknown, Conflict, InvalidInput, Unavailable
    from cj_message.domain import CommitUnknown as MessageCommitUnknown
    token = host.credential()
    try:
        return host._owned(token, lambda context: work(context, token))
    except (CommitUnknown, MessageCommitUnknown):
        return 'unknown', None, (), ()
    except (Conflict, Unavailable, InvalidInput) as error:
        _AUDIT.info('LIO_MEMORY_CHAT_ACTION_REFUSED run_id=%s error=%s', binding.run_id, type(error).__name__)
        return ('unknown' if reached else 'failed'), None, (), ()
    except Exception as error:
        from cj_agent.worker import _NEVER_SWALLOWED
        if isinstance(error, _NEVER_SWALLOWED):
            raise
        _AUDIT.info('LIO_MEMORY_CHAT_ACTION_FAILED run_id=%s error=%s', binding.run_id, type(error).__name__)
        return ('unknown' if reached else 'failed'), None, (), ()


def _apply(worker, binding, operation, slots, new, *, corroborate_only=False, target_sha=None):
    """`(outcome, item_sha, titles, candidate_shas)`; outcome is a key of REPLIES (or None when `corroborate_only`)."""
    from cj_memory.domain import Unavailable
    from cj_memory_management.service import query_in_transaction
    from cj_message.lio_plan_memory import kept_item
    host = worker.lio_memory
    candidates = host.candidates
    action_id = _action_id(binding.run_id)
    done = 'stopped' if operation == 'pause' else 'changed'
    reached = []

    def work(context, token):
        repository, principal, guard = candidates.collection._binding(context, token)
        if repository.scope != binding.scope:
            raise Unavailable('memory binding differs from the RUN')
        with repository.transaction() as memory:
            memory.lock_scope()
            existing = query_in_transaction(memory, action_id)
            if existing is not None and not corroborate_only:
                outcome = _replay_outcome(memory, existing, done)
                return outcome, (None if outcome == 'none' else _item_sha(existing.item_id)), (), ()
            if target_sha is not None:
                found = _find_by_digest(memory, target_sha, ('active', 'withdrawn'))
                if found is None or not kept_item(found.command):
                    return 'none', None, (), ()
                if found.status == 'withdrawn':
                    return ('cleaning' if _item_is_cleaning(memory, found.command.item_id) else 'none'), None, (), ()
                visible = [found]
            else:
                items = [item for item in memory.effective('self', None)
                         if item.command.extent == 'long_term' and item.command.slot in slots]
                visible = sorted((item for item in items if kept_item(item.command)),
                                 key=lambda item: item.command.item_id)
            if not visible:
                if corroborate_only:
                    return None, None, (), ()
                if _has_cleaning_item(memory, slots):
                    return 'cleaning', None, (), ()
                return 'none', None, (), ()
            if len(visible) > 1:
                if corroborate_only:
                    return None, None, (), ()
                return ('several', None,
                        tuple(' '.join(item.command.text.split()) for item in visible),
                        tuple(_item_sha(item.command.item_id) for item in visible))
            item, = visible
            if operation == 'edit' and item.command.slot in FREE_TEXT_SLOTS:
                if corroborate_only:
                    return None, None, (), ()
                return ('several_free_text', None, (' '.join(item.command.text.split()),), ())
            if operation == 'edit' and _same_value(item.command.slot, item.command.text, new):
                return 'corroborated', _item_sha(item.command.item_id), (), ()
            if corroborate_only:
                return None, None, (), ()
            write_text = new
            result_outcome = done
            if operation == 'edit' and item.command.slot in MULTI_VALUE_SLOTS:
                merged = _merge_multi_value(item.command.slot, item.command.text, new)
                if merged is None:
                    return ('multi_full', None, (' '.join(item.command.text.split()),), ())
                write_text = merged
                result_outcome = 'appended'
            elif operation == 'edit' and item.command.slot not in SINGLE_VALUE_SLOTS:
                return ('several_free_text', None, (' '.join(item.command.text.split()),), ())
            _apply_tx_action(memory, action_id, operation, item, write_text, candidates, principal, guard)
            reached.append(True)  # only the commit is left
        return result_outcome, _item_sha(item.command.item_id), (), ()

    if corroborate_only:
        try:
            token = host.credential()
            return host._owned(token, lambda context: work(context, token))
        except Exception:
            return None, None, (), ()
    return _run_owned(binding, host, work, reached)


def _apply_undo(worker, binding, ref_action_id, target_sha):
    """Revert the preceding chat action (`edit` or `pause`) if the item has not moved since."""
    from cj_memory.domain import Unavailable
    from cj_memory.typed import parse_stored
    from cj_memory_management.service import query_in_transaction
    from cj_message.lio_plan_memory import kept_item
    from .lio_memory_preferences import sensitive
    host = worker.lio_memory
    candidates = host.candidates
    action_id = _action_id(binding.run_id)
    reached = []

    def work(context, token):
        repository, principal, guard = candidates.collection._binding(context, token)
        if repository.scope != binding.scope:
            raise Unavailable('memory binding differs from the RUN')
        with repository.transaction() as memory:
            memory.lock_scope()
            existing = query_in_transaction(memory, action_id)
            if existing is not None:
                outcome = _replay_outcome(memory, existing, 'undone')
                return outcome, (None if outcome == 'none' else _item_sha(existing.item_id)), (), ()
            cur = getattr(memory, 'cur', None)
            if cur is None:
                return 'failed', None, (), ()
            cur.execute(
                'SELECT a.item_id,a.operation,a.version,a.status,p.approved_input '
                'FROM cj_memory_management_action a '
                'LEFT JOIN cj_memory_source p ON (p.scope,p.source_id)=(a.scope,a.previous_source_id) '
                'WHERE a.scope=%s AND a.action_id=%s',
                (memory.scope, ref_action_id),
            )
            row = cur.fetchone()
            if row is None:
                return 'failed', None, (), ()
            item_id, prev_op, prev_version, _, prev_raw = row
            if _item_sha(item_id) != target_sha:
                return 'failed', None, (), ()
            item = memory.detail(item_id)
            if item is None:
                return 'none', None, (), ()
            if item.status == 'withdrawn':
                return ('cleaning' if (kept_item(item.command) and _item_is_cleaning(memory, item_id)) else 'none'), None, (), ()
            if not kept_item(item.command):
                return 'none', None, (), ()
            if item.version != prev_version:
                return 'stale', None, (), ()
            if prev_op == 'edit':
                if item.status != 'active' or prev_raw is None:
                    return 'failed', None, (), ()
                previous = parse_stored(bytes(prev_raw))
                if previous.item_id != item_id or not kept_item(previous) or sensitive(previous.text):
                    return 'failed', None, (), ()
                _apply_tx_action(memory, action_id, 'edit', item, previous.text, candidates, principal, guard)
            elif prev_op == 'pause':
                if item.status != 'disabled':
                    return 'failed', None, (), ()
                _apply_tx_action(memory, action_id, 'resume', item, None, candidates, principal, guard)
            else:
                return 'failed', None, (), ()
            reached.append(True)
        return 'undone', target_sha, (), ()

    return _run_owned(binding, host, work, reached)


def _check_kept_long_term(worker, binding, target_sha):
    from cj_memory.domain import Unavailable
    from cj_message.lio_plan_memory import kept_item
    host = worker.lio_memory
    candidates = host.candidates

    def work(context, token):
        repository, _, _ = candidates.collection._binding(context, token)
        if repository.scope != binding.scope:
            raise Unavailable('memory binding differs from the RUN')
        with repository.transaction() as memory:
            memory.lock_scope()
            item = _find_by_digest(memory, target_sha, ('active', 'withdrawn'))
            if item is None or not kept_item(item.command):
                return 'none', None, (), ()
            if item.status == 'withdrawn':
                return ('cleaning' if _item_is_cleaning(memory, item.command.item_id) else 'none'), None, (), ()
            return 'kept_long_term', target_sha, (), ()

    return _run_owned(binding, host, work, [])


def _recapture(worker, binding, outcome):
    if outcome in ('stopped', 'changed', 'appended', 'undone', 'unknown', 'cleaning'):
        worker.memory_run = (worker.history_adapter.capture(binding) if worker.memory_history
                             else worker.memory.capture(binding))


def _build_result(worker, binding, command_locale, operation, outcome, item_sha, titles, candidate_shas, *,
                  pending_op=None, corroborations=0, ref_action_id=None, ref_outcome=None, notice=None):
    action_id = _action_id(binding.run_id)
    if titles:
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            titles = ()  # Memory is off or unreadable: show none of their words or digests.
            candidate_shas = ()
            pending_op = None
    status = OUTCOME_STATUS[outcome]
    if notice is None:
        if outcome in ('changed', 'appended', 'corroborated'):
            notice = NOTICE_EDIT_UNDO_KEEP
        elif outcome == 'stopped':
            notice = NOTICE_UNDO
        else:
            notice = ()
    _AUDIT.info('LIO_MEMORY_CHAT_ACTION run_id=%s operation=%s outcome=%s status=%s',
                binding.run_id, operation, outcome, status)
    _recapture(worker, binding, outcome)
    if outcome == 'corroborated':
        sentence = _corroborated_sentence(command_locale, corroborations)
    elif outcome in ('several', 'several_free_text', 'multi_full'):
        if titles:
            head = REPLIES[outcome][command_locale]
            sentence = '\n'.join((head, *(f'{idx}. {title}' for idx, title in enumerate(titles, 1))))
        else:
            sentence = REPLIES[outcome + '_hidden'][command_locale]
    else:
        sentence = REPLIES[outcome][command_locale]
    effect = _encode_effect(
        action_id=action_id,
        operation=operation,
        outcome=outcome,
        status=status,
        item_sha256=item_sha,
        candidates=candidate_shas if outcome == 'several' else (),
        pending_op=pending_op if outcome == 'several' and candidate_shas else None,
        corroborations=corroborations if outcome == 'corroborated' else 0,
        notice=notice,
        ref_action_id=ref_action_id,
        ref_outcome=ref_outcome,
    )
    return ChatActionResult(
        sentence=sentence,
        listed=bool(titles),
        operation=operation,
        outcome=outcome,
        status=status,
        action_id=action_id,
        corroborations=corroborations if outcome == 'corroborated' else 0,
        notice=notice,
        effect=effect,
    )


def execute(worker, binding, command, text):
    """`ChatActionResult` when this command was taken here, else None (R-0's fixed sentence then stands)."""
    if not enabled() or command.kind not in ('forget', 'change', 'remember'):
        return None
    if getattr(worker.lio_memory, 'candidates', None) is None or worker.memory is None:
        return None
    if command.kind == 'remember':
        if getattr(worker, 'lio_no_memory_extract', None) == binding.run_id:
            return None
        parsed_remember = _parse_remember_single(text)
        if parsed_remember is None:
            return None
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            return None
        slot, body = parsed_remember
        outcome, item_sha, titles, candidate_shas = _apply(
            worker, binding, 'edit', (slot,), body, corroborate_only=True)
        if outcome != 'corroborated' or not item_sha:
            return None
        count = _prior_corroborations(worker.lio_memory, binding, item_sha) + 1
        return _build_result(worker, binding, command.locale, 'corroborate', 'corroborated', item_sha, titles,
                             candidate_shas, corroborations=count, ref_outcome='corroborated')
    parsed = parse(command.kind, text)
    if parsed is None:
        return None
    operation, slots, new = parsed
    if operation == 'edit':
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            return None  # nothing new is stored without consent; stopping stays possible
    outcome, item_sha, titles, candidate_shas = _apply(worker, binding, operation, slots, new)
    count = (_prior_corroborations(worker.lio_memory, binding, item_sha) + 1
             if outcome == 'corroborated' and item_sha else 0)
    pending_op = operation if outcome == 'several' and candidate_shas else None
    ref_action_id = _action_id(binding.run_id) if outcome in ('changed', 'appended', 'stopped') else None
    ref_outcome = outcome if outcome in ('corroborated', 'changed', 'appended', 'stopped') else None
    return _build_result(worker, binding, command.locale, 'corroborate' if outcome == 'corroborated' else operation,
                         outcome, item_sha, titles, candidate_shas, pending_op=pending_op, corroborations=count,
                         ref_action_id=ref_action_id, ref_outcome=ref_outcome)


def follow_up(worker, binding, text, locale, earlier):
    """`ChatActionResult` when `text` answers the preceding chat action's list or notice bar, else None."""
    if not enabled() or getattr(worker.lio_memory, 'candidates', None) is None or worker.memory is None:
        return None
    parsed = parse_follow_up(text)
    if parsed is None:
        return None
    seq = getattr(binding, 'message_sequence', None)
    if seq is None:
        return None
    latest = _latest_action_event(worker.lio_memory, binding)
    if latest is None:
        return None
    last_seq, event = latest
    if last_seq != seq - 1:
        return None
    kind, value = parsed
    lang = 'en' if locale == 'en' else 'zh'
    if kind == 'pick':
        if (event.get('outcome') != 'several' or not event.get('candidates')
                or event.get('pending_op') not in ('pause', 'edit')):
            return None
        candidates = tuple(event['candidates'])
        if not (1 <= value <= len(candidates)):
            return _build_result(worker, binding, lang, 'pick', 'bad_pick', None, (), ())
        target_sha = candidates[value - 1]
        pending_op = event['pending_op']
        new_text = None
        if pending_op == 'edit':
            from cj_message.lio_plan_memory import _consent_state
            if _consent_state(worker, binding) is not True or not earlier:
                return _build_result(worker, binding, lang, 'edit', 'failed', None, (), ())
            prev = parse('change', earlier[-1])
            if prev is None or prev[0] != 'edit':
                return _build_result(worker, binding, lang, 'edit', 'failed', None, (), ())
            new_text = prev[2]
        outcome, item_sha, titles, candidate_shas = _apply(
            worker, binding, pending_op, (), new_text, target_sha=target_sha)
        count = (_prior_corroborations(worker.lio_memory, binding, item_sha) + 1
                 if outcome == 'corroborated' and item_sha else 0)
        ref_action_id = _action_id(binding.run_id) if outcome in ('changed', 'appended', 'stopped') else None
        ref_outcome = outcome if outcome in ('corroborated', 'changed', 'appended', 'stopped') else None
        return _build_result(worker, binding, lang, 'corroborate' if outcome == 'corroborated' else pending_op,
                             outcome, item_sha, titles, candidate_shas, corroborations=count,
                             ref_action_id=ref_action_id, ref_outcome=ref_outcome)
    notice = tuple(event.get('notice') or ())
    notice_key = 'edit' if kind == 'prompt_edit' else kind
    if notice_key not in notice:
        return None
    item_sha = event.get('item_sha256')
    ref_action_id = event.get('ref_action_id')
    ref_outcome = event.get('ref_outcome') or (
        event.get('outcome') if event.get('outcome') in ('corroborated', 'changed', 'appended', 'stopped') else None
    )
    if kind == 'undo':
        if ref_outcome == 'corroborated':
            return _build_result(worker, binding, lang, 'undo', 'undone_corroboration', item_sha, (), ())
        from cj_message.lio_plan_memory import _consent_state
        if not ref_action_id or not item_sha or _consent_state(worker, binding) is not True:
            return _build_result(worker, binding, lang, 'undo', 'failed', None, (), ())
        outcome, res_sha, _, _ = _apply_undo(worker, binding, ref_action_id, item_sha)
        return _build_result(worker, binding, lang, 'undo', outcome, res_sha, (), ())
    if kind == 'keep_long_term':
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            return None
        if not item_sha:
            return _build_result(worker, binding, lang, 'keep_long_term', 'none', None, (), ())
        outcome, res_sha, _, _ = _check_kept_long_term(worker, binding, item_sha)
        kept_notice = tuple(n for n in notice if n != 'keep_long_term') if outcome == 'kept_long_term' else ()
        kept_ref_action = ref_action_id if outcome == 'kept_long_term' else None
        kept_ref_outcome = ref_outcome if outcome == 'kept_long_term' else None
        return _build_result(worker, binding, lang, 'keep_long_term', outcome, res_sha, (), (),
                             ref_action_id=kept_ref_action, ref_outcome=kept_ref_outcome, notice=kept_notice)
    if kind == 'prompt_edit':
        from cj_message.lio_plan_memory import _consent_state
        if _consent_state(worker, binding) is not True:
            return None
        kept_notice = tuple(n for n in notice if n != 'edit')
        return _build_result(worker, binding, lang, 'prompt_edit', 'prompt_edit', item_sha, (), (),
                             ref_action_id=ref_action_id, ref_outcome=ref_outcome, notice=kept_notice)
    return None


def handle(worker, binding, command, text):
    """`(sentence, listed)` when this command was taken here, else None (R-0's fixed sentence then stands)."""
    result = execute(worker, binding, command, text)
    if result is None:
        return None
    return result.sentence, result.listed
