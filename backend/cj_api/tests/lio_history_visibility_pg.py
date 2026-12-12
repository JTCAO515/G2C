"""Exercise both history switches with signed Lio turns and the restricted PostgreSQL role."""
import json
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

import dev_auth
import run_worker
from cj_agent.provider import FakeProvider
from cj_api.lio_dialogue_history import NOT_SHOWN
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_worker_context import checker_for
from cj_memory.typed_api import create_local_typed_app
from runtime_adapter.contract import encode


def check_history(api, headers, database, auth, subject, scope, memory, root):
    old, new = 'Old quiet travel pace.', 'New brisk travel pace.'
    question = 'First time in China, any tips?'
    packets = []

    class Recall(FakeProvider):
        def stream(self, messages, system=None):
            packets.append(messages)
            packet = next(m['content'] for m in messages if m['content'].startswith('Stored memory data'))
            items = json.loads(packet.split('\n', 1)[1])['items']
            yield 'Travel preference: ' + ', '.join(item['text'] for item in items)

    def worker(owner):
        return run_worker._worker_for_scope(database, Recall(), auth, owner, checker_for(auth),
            memory_configuration=memory, demo_planning=True, national_planning=True,
            lio_confirmation=load_confirmation_signer(auth))

    def turn(host, signed, mid, conversation=None):
        target = dict(new_conversation=True) if conversation is None else dict(conversation_id=conversation)
        reply = api.post('/v2/lio/messages', headers=signed, content=encode(dict(
            version='LIO-message.2', message_id=mid, locale='en', text=question, **target)))
        assert reply.status_code == 200, reply.text
        before = len(packets)
        outcome, = host.process()
        assert (outcome.message_id, outcome.status) == (mid, 'completed'), outcome
        assert len(packets) == before + 1
        return reply.json()['conversation_id'], packets[-1]

    def assistant(messages):
        return [m['content'] for m in messages if m['role'] == 'assistant']

    with TestClient(create_local_typed_app(conninfo_path=root/'connection.json', auth_dir=auth,
                                          configuration=memory.collection)) as manager:
        item = 'history-pace'
        saved = manager.post('/v2/memories', headers=headers, content=encode(dict(
            version='MEMORY-manual.2', operation_id='save-history-pace', item_id=item, subject='self',
            slot='travel.pace', kind='preference', text=old, extent='long_term', occurred_at='synthetic', context=None)))
        assert saved.status_code == 200, saved.text
        host = worker(scope)
        other = 'projection-foreign'
        other_headers = dict(headers, Authorization='Bearer ' + dev_auth.token(auth, other, 30))
        other_host = worker(scope_for(ISSUER, other))
        first, _ = turn(host, headers, 'first')
        foreign, _ = turn(other_host, other_headers, 'foreign-first')
        # Only the dialogue history reads replies (CJ_LIO_ASSISTANT_CONTEXT retired, #2657); with it off there are none.
        for dialogue in ('1',):
            switches = {'CJ_LIO_DIALOGUE_HISTORY': dialogue, 'CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON': 'all'}
            with patch.dict(os.environ, switches):
                _, before = turn(host, headers, 'before-' + dialogue, first)
                assert any(old in reply for reply in assistant(before)), before
        for version, operation in enumerate(('pause', 'edit', 'resume'), start=1):
            action = dict(version='MEMORY-management.2', action_id='history-' + operation, item_id=item,
                          operation=operation, expected_version=version, expected_source_version=1)
            if operation == 'edit':
                action.update(text=new, context=None)
            result = manager.post('/v2/memory-management-actions', headers=headers, content=encode(action))
            assert result.status_code == 200, result.text
        assert result.json()['receipt']['status'] == 'active'
        leaks, unexpected_replies = [], []
        for dialogue in ('0', '1'):
            with patch.dict(os.environ, {'CJ_LIO_DIALOGUE_HISTORY': dialogue, 'CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON': 'all'}):
                _, after = turn(host, headers, 'after-' + dialogue, first)
                if any(old in message['content'] for message in after):
                    leaks.append(dialogue)
                assert any(new in m['content'] for m in after), after
                if set(assistant(after)) != ({NOT_SHOWN['en']} if dialogue == '1' else set()):
                    unexpected_replies.append(dialogue)
                _, control = turn(other_host, other_headers, 'foreign-after-' + dialogue, foreign)
                if dialogue == '1':
                    assert any(reply.startswith('Travel preference:') for reply in assistant(control)), control
                else:   # no reply is read without the dialogue history (CJ_LIO_ASSISTANT_CONTEXT retired, #2657)
                    assert assistant(control) == [], control
        assert not leaks and not unexpected_replies, dict(old_preference_in=leaks, unexpected_history_in=unexpected_replies)
    print('PASS pause -> edit -> resume: neither model input contains the old reply, new Memory remains, '
          'foreign history remains usable with the dialogue history and absent without it')
