"""Project one immutable ordinary Home AX snapshot, without rewriting text.

This is not a conversation-ID observer. Native originals must independently
match the complete ordered text before the C joint gate can accept it.
"""


class EvidenceUnknown(ValueError):
    pass


ERROR_IDENTIFIERS = frozenset({
    'lio.failure', 'lio.read.failure', 'lio.chat.recovery', 'lio.reply.unavailable',
    'lio.position.notice', 'lio.session.notice', 'lio.read.retry', 'lio.chat.unconfirmed-draft',
    'lio.unsent.message', 'lio.consent.ai-off', 'lio.archive.failure',
})
# Waiting is not a failure, but the chat cannot respond until the action it waits on finishes.
WAITING_IDENTIFIERS = frozenset({'lio.memory.waiting'})
HISTORY_ERRORS = frozenset({'Couldn’t show your conversations.', '暂时看不到对话。'})


def semantic_nodes(nodes):
    """A parent carrying an identifier and its children describe one element."""
    end_depth = None
    for node in nodes:
        if end_depth is not None and node['depth'] > end_depth:
            continue
        end_depth = None
        if node['identifier'].startswith('lio.'):
            yield node
            if node['identifier'] in {'lio.question', 'lio.answer', 'lio.opening', 'lio.composer'}:
                end_depth = node['depth']
        elif node['label'] in HISTORY_ERRORS:
            yield node


def chat_controls_ready(nodes):
    """Observe enabled chat input separately from the Settings entry."""
    if any(node['progress_indicator'] or node['identifier'] in {'lio.progress', 'lio.session.progress'}
           for node in nodes):
        return False
    if any(node['identifier'] in ERROR_IDENTIFIERS | WAITING_IDENTIFIERS for node in nodes):
        return False
    controls = {}
    for node in semantic_nodes(nodes):
        controls.setdefault(node['identifier'], []).append(node)
    composers = controls.get('lio.composer', [])
    if len(composers) != 1:
        return False
    if 'lio.chat.settings' not in controls:
        menu = controls.get('lio.menu', [])
        return bool(menu) and all(node['enabled'] and not node['value'] for node in menu)
    # Settings carries the old menu's busy value, which covers memory and trip waits.
    if not all(node['enabled'] and not node['value'] for node in controls['lio.chat.settings']):
        return False
    if not composers[0]['enabled']:
        return False
    send = controls.get('lio.send', [])
    if send:
        return len(send) == 1 and send[0]['enabled']
    # Empty input has a keyboard control instead of a Send button. A draft
    # still needs the real enabled Send button before it can be submitted.
    return (composers[0]['value'].strip() in {'', 'Ask Lio…', '问 Lio…'}
            and any(node['enabled'] for node in controls.get('lio.voice', [])))


def project(nodes):
    transcript, errors = [], []
    draft, composer_seen, progress, greetings = '', False, False, 0
    progress = any(node['progress_indicator'] for node in nodes)
    answers_complete = True
    loaded_empty_content = False
    for node in semantic_nodes(nodes):
        identifier = node['identifier']
        text = node['value'] if node['value'] else node['label']
        if identifier == 'lio.question':
            if not text:
                raise EvidenceUnknown('Actual question text is unavailable')
            transcript.append(dict(question=text, answer=''))
        elif identifier == 'lio.answer':
            if not transcript or transcript[-1]['answer']:
                raise EvidenceUnknown('The complete ordered question/answer hierarchy is unavailable')
            transcript[-1]['answer'] = node['label']
            answers_complete = answers_complete and node['value'] in {'Reply complete', '回复已完成'}
        elif identifier == 'lio.composer':
            if composer_seen:
                raise EvidenceUnknown('Actual composer is ambiguous')
            composer_seen, draft = True, node['value']
        elif identifier == 'lio.progress':
            progress = True
        elif identifier == 'lio.opening':
            greetings += 1
            loaded_empty_content = True
        elif identifier == 'lio.chat-home' or identifier.startswith('lio.example.'):
            loaded_empty_content = True
        if identifier in ERROR_IDENTIFIERS or node['label'] in HISTORY_ERRORS:
            errors.append(text)
    return dict(transcript=transcript, draft=draft, errors=errors, greeting_count=greetings,
                body_complete=composer_seen and chat_controls_ready(nodes) and not progress and not errors
                    and answers_complete and (bool(transcript) or loaded_empty_content)
                    and all(turn['answer'] for turn in transcript))
