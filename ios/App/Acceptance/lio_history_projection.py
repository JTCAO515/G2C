"""Assemble observed history rows by the App's accessible position, never a MID."""
import re

from lio_basic_ui_projection import EvidenceUnknown, semantic_nodes

ROW = re.compile(r'lio\.position\.([0-9]+)\.loaded\.([0-9]+)\.earlier\.([012])')
GLOBAL_ERRORS = {'lio.read.failure', 'lio.read.retry', 'lio.chat.recovery', 'lio.position.notice',
                 'lio.session.notice', 'lio.earlier.failure', 'lio.history.failure', 'lio.reply.unavailable',
                 'lio.archive.failure'}
COMPLETE = {'Reply complete', '回复已完成'}
ARCHIVE_READ_ONLY_CONTROLS = frozenset({
    'lio.composer', 'lio.send', 'lio.resend', 'lio.voice', 'lio.chat.new', 'lio.chat.resume', 'lio.earlier',
})
ARCHIVE_INDEX_ERRORS = frozenset({
    'Session unavailable. Reopen Settings.', '会话不可用，请重新打开设置。',
    'Couldn’t read the chat list.', '暂时打不开旧对话列表。',
})
ARCHIVE_INDEX_CHROME = frozenset({'Settings', '设置', 'Past chats', '旧对话', 'Back', '返回', 'Try again', '重试'})
ARCHIVE_DETAIL_BANNERS = frozenset({'Read only · Text messages only', '只读 · 仅显示文字消息'})
ARCHIVE_DETAIL_ERRORS = frozenset({
    'Session unavailable. Reopen Settings.', '会话不可用，请重新打开设置。',
    'Couldn’t load these messages.', '暂时看不到这部分消息。',
})
ARCHIVE_DETAIL_EMPTY = frozenset({'No messages in this chat.', '这段对话没有消息。'})
ARCHIVE_DETAIL_EARLIER = frozenset({'Earlier messages', '更早的消息'})
ARCHIVE_DETAIL_SKIP = ARCHIVE_DETAIL_BANNERS | ARCHIVE_DETAIL_EMPTY | ARCHIVE_DETAIL_EARLIER | frozenset({
    'Settings', '设置', 'Past chats', '旧对话', 'Read only', '只读', 'Back', '返回', 'Try again', '重试',
})
ARCHIVE_SPEAKER_USER = frozenset({'You', '你'})
ARCHIVE_INCOMPLETE = frozenset({'Reply incomplete.', '回复尚未完成。'})
ARCHIVE_UNAVAILABLE = frozenset({'Reply unavailable.', '未能取得回复。'})
ARCHIVE_NO_TEXT = frozenset({'No text reply.', '没有文字回复。'})
ARCHIVE_WITHHELD = frozenset({'Text unavailable.', '这段文字无法显示。'})
BUTTON_ELEMENT_TYPE = 9
STATIC_TEXT_ELEMENT_TYPE = 48


class HistoryProjection:
    def __init__(self):
        self.count = None
        self.rows = {}

    def ingest(self, nodes):
        groups = [(index, match) for index, node in enumerate(nodes) if (match := ROW.fullmatch(node['identifier']))]
        counts = {int(match[2]) for _, match in groups}
        more_values = {match[3] for _, match in groups}
        errors = [node['label'] or node['value'] for node in nodes if node['identifier'] in GLOBAL_ERRORS]
        progress = (any(node['progress_indicator'] for node in nodes)
                    or any(node['identifier'] == 'lio.answer' and node['value'] not in COMPLETE
                           for node in semantic_nodes(nodes)))
        if len(counts) > 1 or len(more_values) > 1:
            return self.view(errors, progress=True, earlier=True)
        if not groups:
            has_turn = any(node['identifier'] in {'lio.question', 'lio.answer', 'lio.failure'} for node in nodes)
            # Positive proof of an empty chat: the new chat home container (exact id; LioHome renders it
            # only for a loaded, turn-free, failure-free timeline) or a legacy shortcut. lio.opening is not proof.
            empty = (any(node['identifier'] == 'lio.chat-home' or node['identifier'].startswith('lio.example.')
                         for node in nodes)
                     and not has_turn and not progress and not errors)
            if empty:
                self.count, self.rows = 0, {}
            return self.view(errors, progress=progress, earlier=not empty)
        count = counts.pop()
        if count != self.count:
            self.count, self.rows = count, {}
        phase = more_values.pop()
        earlier = phase != '0'
        progress = progress or phase == '2'
        # Position belongs to the actual visible Lio byline. Preserve the
        # established question/answer identifiers and collect only a complete
        # question -> one byline -> answer/failure block in this same snapshot.
        semantic = list(semantic_nodes(nodes))
        starts = [i for i, node in enumerate(semantic) if node['identifier'] == 'lio.question']
        for offset, start in enumerate(starts):
            end = starts[offset + 1] if offset + 1 < len(starts) else len(semantic)
            children = semantic[start:end]
            positions = [ROW.fullmatch(node['identifier']) for node in children
                         if ROW.fullmatch(node['identifier'])]
            if len(positions) != 1:
                continue
            match = positions[0]
            ordinal = int(match[1])
            if not 0 <= ordinal < count:
                raise EvidenceUnknown('Actual UI position is outside its loaded range')
            questions = [n for n in children if n['identifier'] == 'lio.question']
            answers = [n for n in children if n['identifier'] == 'lio.answer']
            failures = [n for n in children if n['identifier'] == 'lio.failure']
            if len(questions) != 1:
                continue
            question = questions[0]['value'] or questions[0]['label']
            if not question:
                continue
            if ordinal in self.rows and self.rows[ordinal]['question'] != question:
                raise EvidenceUnknown('An observed UI question changed without a page-generation change')
            if len(failures) == 1 and failures[0]['label'] and not answers:
                row = dict(question=question, answer=None, visible_failure=True, failure_label=failures[0]['label'])
            elif len(answers) == 1 and answers[0]['label'] and answers[0]['value'] in COMPLETE and not failures:
                row = dict(question=question, answer=answers[0]['label'], visible_failure=False)
            else:
                self.rows.pop(ordinal, None)
                continue
            if ordinal in self.rows and self.rows[ordinal] != row:
                raise EvidenceUnknown('An observed UI position changed without a page-generation change')
            self.rows[ordinal] = row
        return self.view(errors, progress=progress, earlier=earlier)

    def view(self, errors, *, progress, earlier):
        complete = (self.count is not None and set(self.rows) == set(range(self.count))
                    and not progress and not earlier and not errors)
        return dict(transcript=[self.rows[index] for index in sorted(self.rows)], errors=errors,
                    body_complete=complete, loaded_count=self.count, earlier_available=earlier,
                    observed_indices=sorted(self.rows))


def _node_text(node):
    return node.get('value') or node.get('label') or ''


def project_archive_index(nodes):
    """Project Settings -> Past chats (read only) index without inventing row identifiers."""
    read_only = not any(node['identifier'] in ARCHIVE_READ_ONLY_CONTROLS for node in nodes)
    progress = any(node.get('progress_indicator') for node in nodes)
    errors = []
    for node in nodes:
        text = _node_text(node)
        if node['identifier'] in GLOBAL_ERRORS or text in ARCHIVE_INDEX_ERRORS:
            errors.append(text)
    empty_marker = any(node['identifier'] == 'lio.archive.empty' for node in nodes)
    notice_marker = any(node['identifier'] == 'lio.archive.notice' for node in nodes)
    rows = []
    for node in nodes:
        if node['identifier']:
            continue
        if node.get('type') != BUTTON_ELEMENT_TYPE:
            continue
        label = node.get('label', '')
        if not label or label in ARCHIVE_INDEX_CHROME:
            continue
        rows.append(dict(row_key=f'row-{len(rows)}', label=label, enabled=bool(node.get('enabled', True))))
    consistent = not (empty_marker and bool(rows))
    complete = read_only and not progress and not errors and (empty_marker or notice_marker) and consistent
    return dict(
        mode='settings_archive_read_only',
        empty=empty_marker and not rows,
        notice=notice_marker,
        read_only=read_only,
        rows=rows,
        errors=errors,
        body_complete=complete,
    )


def project_archive_detail(nodes):
    """Project Settings -> Past chats -> Read only detail without composer/edit controls."""
    read_only = not any(node['identifier'] in ARCHIVE_READ_ONLY_CONTROLS for node in nodes)
    banner = any(_node_text(node) in ARCHIVE_DETAIL_BANNERS for node in nodes)
    progress = any(node.get('progress_indicator') for node in nodes)
    errors = []
    for node in nodes:
        text = _node_text(node)
        if node['identifier'] in GLOBAL_ERRORS or text in ARCHIVE_DETAIL_ERRORS:
            errors.append(text)
    earlier_available = any(
        _node_text(node) in ARCHIVE_DETAIL_EARLIER and node.get('type') == BUTTON_ELEMENT_TYPE
        for node in nodes
    )
    empty_detail = any(_node_text(node) in ARCHIVE_DETAIL_EMPTY for node in nodes)
    texts = [
        _node_text(node)
        for node in nodes
        if not node['identifier']
        and node.get('type') == STATIC_TEXT_ELEMENT_TYPE
        and _node_text(node)
        and _node_text(node) not in ARCHIVE_DETAIL_SKIP
        and _node_text(node) not in ARCHIVE_DETAIL_ERRORS
    ]
    transcript = []
    incomplete_reply = False
    index = 0
    while index < len(texts):
        if texts[index] not in ARCHIVE_SPEAKER_USER:
            incomplete_reply = True
            index += 1
            continue
        if index + 3 >= len(texts):
            incomplete_reply = True
            break
        question = texts[index + 1]
        if texts[index + 2] != 'Lio':
            incomplete_reply = True
            break
        cursor = index + 3
        end = cursor
        while end < len(texts) and texts[end] not in ARCHIVE_SPEAKER_USER:
            end += 1
        reply_texts = texts[cursor:end]
        if question in ARCHIVE_WITHHELD:
            incomplete_reply = True
        elif not reply_texts or any(item in ARCHIVE_INCOMPLETE for item in reply_texts):
            incomplete_reply = True
        elif any(item in ARCHIVE_UNAVAILABLE for item in reply_texts):
            if (
                len(reply_texts) == 1
                or (
                    len(reply_texts) == 2
                    and reply_texts[1] in ARCHIVE_UNAVAILABLE
                    and reply_texts[0] not in (ARCHIVE_NO_TEXT | ARCHIVE_UNAVAILABLE | ARCHIVE_INCOMPLETE)
                )
            ):
                transcript.append(dict(
                    question=question,
                    answer=None,
                    visible_failure=True,
                    failure_label=reply_texts[-1],
                ))
            else:
                incomplete_reply = True
        elif len(reply_texts) == 1 and reply_texts[0] not in ARCHIVE_WITHHELD:
            if reply_texts[0] in ARCHIVE_NO_TEXT:
                transcript.append(dict(question=question, answer='', visible_failure=False))
            else:
                transcript.append(dict(question=question, answer=reply_texts[0], visible_failure=False))
        else:
            incomplete_reply = True
        index = end
    consistent = not (empty_detail and bool(transcript))
    complete = (
        read_only and banner and not progress and not errors
        and not earlier_available and not incomplete_reply
        and (empty_detail or bool(transcript)) and consistent
    )
    return dict(
        mode='settings_archive_read_only',
        banner=banner,
        read_only=read_only,
        transcript=transcript,
        errors=errors,
        earlier_available=earlier_available,
        body_complete=complete,
    )
