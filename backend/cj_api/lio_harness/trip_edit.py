"""What a trip_edit turn may say (#2644). Pure.

The model decides which change to propose; it does not report it. "I've moved the Great Wall to day 3" after a call that
only made a proposal would tell the traveler their trip changed, and no list of verbs catches every way of writing that
(#3353 review P1). So the answer of this route is written by code from what edit_trip returned, and the model's own words
are shown only when they are one short question back to the traveler and nothing else.
"""
from .intents import EDIT_TRIP, TRIP_EDIT

# What edit_trip tells the model (lio_harness_trip.edit_trip), and what `settle` reads back.
EDIT_TARGET = 'trip:edit'
PROPOSED = '已生成修改建议，等旅客在 App 里确认；还没有改行程，不能说已经改好。'
PROPOSED_REPLACING = ('已生成整体重排修改建议，会替换或删掉以下旅客已确认的安排，等旅客在 App 里确认一次；'
                      '还没有改行程，不能说已经改好。')
_MORE_PREFIX = '另外还有 '
_MORE_SUFFIX = ' 项。'
MAX_LISTED_ITEMS = 20
ACCEPTED = '这次的修改建议旅客已经在 App 里确认过。不要再提交一次。'
UNKNOWN = '提交结果未知，不要重发，也不要说已经改好。'
NOT_SAVED = '没有生成修改建议，行程没有变。'
UNAVAILABLE = '现在不能生成修改建议，行程没有变。告诉旅客可以在 App 的行程页里自己改。'

# What the traveler reads, (zh, en).
REPLIES = {
    'proposed': ('我准备了一份行程修改建议，请在 App 的行程页里查看并确认。你确认之前，行程不会变。',
                 'There is a suggested change to your trip waiting for you in the Trip tab. Your trip stays as it is until '
                 'you confirm it there.'),
    'accepted': ('这一条修改建议你之前在 App 里处理过了，请到行程页看现在的安排。',
                 'You already dealt with this suggestion in the app. The Trip tab shows your trip as it is now.'),
    'unknown': ('我不确定这份修改建议有没有提交成功。请到 App 的行程页看一下，先不用重发。',
                'I am not sure the suggested change went through. Please check the Trip tab before asking again.'),
    'not_proposed': ('这次没能生成修改建议，你的行程没有变。你可以换个说法告诉我要改哪一天的哪一项，或者在 App 的行程页里直接改。',
                     'I could not prepare that change, and your trip is as it was. Tell me which day and which stop to change, '
                     'or edit it directly in the Trip tab.'),
}

# A closed list of how such a question starts. Anything else, however it ends, gets code's sentence: a list of the words
# a report may use cannot be complete ("I put it on day 3, anything else?").
_STARTS_ZH = ('你想', '你要', '你希望', '请问', '哪', '是哪')
_ASKS_ZH = ('哪', '几', '什么')
_STARTS_EN = ('which ', 'what ', 'when ', 'where ', 'do you want ', 'would you like ')
_CLAUSE_MARKS = ',，、:：—–'
_SELF_EN = frozenset({'i', 'we', 'me', 'us'})
# And inside one that starts so, none of these.
_REPORTS_ZH = ('了', '已', '好', '完成', '搞定', '现在是', '✅', '✓')
_REPORTS_EN = frozenset({'done', 've', 'has', 'have', 'had', 'been', 'now', 'moved', 'changed', 'updated', 'swapped',
                         'replaced', 'added', 'removed', 'saved', 'set', 'all'})
_SENTENCE_ENDS = '.!?。！？\n;；'


def _only_a_question(words):
    if not 1 < len(words) <= 160 or words[-1] not in '?？' or any(mark in words[:-1] for mark in _SENTENCE_ENDS):
        return False
    if any(mark in words for mark in _CLAUSE_MARKS):
        return False
    folded = words.casefold()
    latin = ''.join(letter if letter.isascii() and letter.isalpha() else ' ' for letter in folded).split()
    if _REPORTS_EN.intersection(latin) or _SELF_EN.intersection(latin) or any(mark in words for mark in (*_REPORTS_ZH, '我')):
        return False
    if words.startswith(_STARTS_ZH):
        return any(mark in words for mark in _ASKS_ZH)
    return folded.startswith(_STARTS_EN)


def proposed_replacing(names):
    """Code-written tool result for a pending proposal that would replace or remove traveler-confirmed stops."""
    shown = tuple(names[:MAX_LISTED_ITEMS])
    lines = [PROPOSED_REPLACING, *(f'- {name}' for name in shown)]
    rest = len(names) - len(shown)
    if rest > 0:
        lines.append(f'{_MORE_PREFIX}{rest}{_MORE_SUFFIX}')
    return '\n'.join(lines)


def _replacing_items(calls):
    for call in calls:
        if call.get('kind') != 'tool' or call.get('name') != EDIT_TRIP or call.get('withheld'):
            continue
        content = call.get('content', '')
        if not content.startswith(PROPOSED_REPLACING + '\n'):
            continue
        lines = content.split('\n')[1:]
        names = tuple(line[2:] for line in lines if line.startswith('- ') and line[2:])
        more = 0
        for line in lines:
            if line.startswith(_MORE_PREFIX) and line.endswith(_MORE_SUFFIX):
                digits = line[len(_MORE_PREFIX):-len(_MORE_SUFFIX)]
                if digits.isdigit():
                    more = int(digits)
        if names:
            return names, more
    return None


def _conflict_lines(calls):
    """Extract deterministic feasibility conflict warnings appended to PROPOSED or PROPOSED_REPLACING."""
    lines = []
    for call in calls:
        if call.get('kind') != 'tool' or call.get('name') != EDIT_TRIP or call.get('withheld'):
            continue
        content = call.get('content', '')
        if not (content.startswith(PROPOSED + '\n') or content.startswith(PROPOSED_REPLACING + '\n')):
            continue
        for raw in content.split('\n')[1:]:
            if raw.startswith('! ') and raw[2:].strip():
                line = raw[2:].strip()
                if line not in lines:
                    lines.append(line)
    return tuple(lines[:4])


def _with_conflicts(base, calls, chinese):
    conflicts = _conflict_lines(calls)
    if not conflicts:
        return base
    if chinese:
        header = '注意（核查发现冲突，实际可行性仍为未核实）：'
        return base + '\n' + header + '；'.join(conflicts)
    header = 'Note (conflict detected; real-world feasibility remains unverified): '
    return base + '\n' + header + '; '.join(conflicts)


def outcome(calls):
    """The strongest thing the turn's edit_trip calls came to: a proposal that may exist outranks a later refusal."""
    seen = {call['content'] for call in calls
            if call.get('kind') == 'tool' and call.get('name') == EDIT_TRIP and not call.get('withheld')}
    if (PROPOSED in seen
            or any(content.startswith(PROPOSED + '\n') for content in seen)
            or any(content.startswith(PROPOSED_REPLACING + '\n') for content in seen)):
        return 'proposed'
    if ACCEPTED in seen:
        return 'accepted'
    if UNKNOWN in seen:
        return 'unknown'
    return 'not_proposed'


def settle(text, calls, request):
    """The text of a trip_edit turn: code's sentence for what happened, or the model's one clarifying question."""
    came_to = outcome(calls)
    asked = any(call.get('kind') == 'tool' and call.get('name') == EDIT_TRIP for call in calls)
    chinese = request.locale == 'zh' if request.locale else any('\u4e00' <= letter <= '\u9fff' for letter in request.text)
    if came_to == 'proposed':
        replacing = _replacing_items(calls)
        if replacing is not None:
            names, more = replacing
            if chinese:
                listed = '、'.join(names) + (f'等共 {len(names) + more} 项' if more else '')
                base = (f'我准备了一份修改建议，会替换或删掉你已确认的安排：{listed}。'
                        '请在 App 的行程页里查看并确认一次；你确认之前，行程不会变。')
            else:
                listed = ', '.join(names) + (f' (and {more} more)' if more else '')
                base = ('There is a suggested change to your trip that would replace or remove stops you already '
                        f'confirmed: {listed}. Please review and confirm it once in the Trip tab. '
                        'Your trip stays as it is until you confirm it there.')
            return _with_conflicts(base, calls, chinese)
    words = text.strip()
    if came_to == 'not_proposed' and not asked and _only_a_question(words):
        return words
    base = REPLIES[came_to][0 if chinese else 1]
    if came_to == 'proposed':
        return _with_conflicts(base, calls, chinese)
    return base


def applies(route):
    return route.intent is TRIP_EDIT
