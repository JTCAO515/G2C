"""P-3 (#2643): with CJ_LIO_MEMORY_MASK=on, stopping one item withholds only the earlier replies that were given it.

Signed Lio turns through the restricted PostgreSQL role, both history switches, two remembered items: the first answer
is given both, the second (after one item is paused) only the other. Off, every earlier reply is withheld once anything
was stopped (the old rule); on, only the first. The record holds sha256(item_id), never the id.
"""
import json
import os
from hashlib import sha256
from unittest.mock import patch

from fastapi.testclient import TestClient

import run_worker
from cj_agent.provider import FakeProvider
from cj_api.lio_dialogue_history import NOT_SHOWN
from cj_api.local_app import load_confirmation_signer
from cj_api.local_worker_context import checker_for
from cj_memory.typed_api import create_local_typed_app
from runtime_adapter.contract import encode


def check_mask(api, headers, database, auth, subject, scope, memory, root):
    pace, museums = 'Quiet travel pace, please.', 'I enjoy museums.'
    question = 'First time in China, any tips?'
    packets = []

    class Recall(FakeProvider):
        def stream(self, messages, system=None):
            packets.append(messages)
            packet = next(m['content'] for m in messages if m['content'].startswith('Stored memory data'))
            items = json.loads(packet.split('\n', 1)[1])['items']
            yield 'Travel preference: ' + ', '.join(sorted(item['text'] for item in items))

    host = run_worker._worker_for_scope(database, Recall(), auth, scope, checker_for(auth), memory_configuration=memory,
                                        demo_planning=True, national_planning=True,
                                        lio_confirmation=load_confirmation_signer(auth))

    def turn(mid, conversation=None):
        target = dict(new_conversation=True) if conversation is None else dict(conversation_id=conversation)
        reply = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
            version='LIO-message.2', message_id=mid, locale='en', text=question, **target)))
        assert reply.status_code == 200, reply.text
        before = len(packets)
        outcome, = host.process()
        assert (outcome.message_id, outcome.status) == (mid, 'completed'), outcome
        assert len(packets) == before + 1
        return reply.json()['conversation_id'], packets[-1]

    def given(mid):
        with database.connect(scope) as db:
            rows = db.execute("SELECT e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) "
                              "WHERE m.scope=%s AND m.message_id=%s AND e.kind='effect_committed' "
                              "AND e.value LIKE 'lio_memory_given:%%'", (scope, mid)).fetchall()
        return [json.loads(value.split(':', 1)[1]) for value, in rows]

    def assistant(messages):
        return [m['content'] for m in messages if m['role'] == 'assistant']

    def history(dialogue, mask):
        return {'CJ_LIO_DIALOGUE_HISTORY': dialogue, 'CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON': 'all',
                'CJ_LIO_MEMORY_MASK': mask}

    with TestClient(create_local_typed_app(conninfo_path=root/'connection.json', auth_dir=auth,
                                          configuration=memory.collection)) as manager:
        for item, slot, text in (('mask-pace', 'travel.pace', pace), ('mask-museums', 'travel.interests', museums)):
            saved = manager.post('/v2/memories', headers=headers, content=encode(dict(
                version='MEMORY-manual.2', operation_id='save-' + item, item_id=item, subject='self', slot=slot,
                kind='preference', text=text, extent='long_term', occurred_at='synthetic', context=None)))
            assert saved.status_code == 200, saved.text
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_MASK': 'off'}):
            conversation, _ = turn('mask-unrecorded')
        assert given('mask-unrecorded') == []      # switch off: nothing recorded, byte-for-byte as before
        with patch.dict(os.environ, history('1', 'on')):
            turn('mask-both', conversation)
        both = given('mask-both')
        assert [set(g['item_sha256']) for g in both] == [{sha256(b'mask-pace').hexdigest(), sha256(b'mask-museums').hexdigest()}], both
        assert both[0]['complete'] is True
        with database.connect(scope) as db:
            values = [v for v, in db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND value LIKE "
                                              "'lio_memory_given:%%'", (scope,)).fetchall()]
        assert values and not any('mask-pace' in v or 'mask-museums' in v or pace in v for v in values), values
        paused = manager.post('/v2/memory-management-actions', headers=headers, content=encode(dict(
            version='MEMORY-management.2', action_id='mask-pause-pace', item_id='mask-pace', operation='pause',
            expected_version=1, expected_source_version=1)))
        assert paused.status_code == 200, paused.text
        with patch.dict(os.environ, history('1', 'on')):
            turn('mask-museums-only', conversation)
        assert [set(g['item_sha256']) for g in given('mask-museums-only')] == [{sha256(b'mask-museums').hexdigest()}]
        seen = {}
        for dialogue in ('0', '1'):
            for mask in ('off', 'on'):
                with patch.dict(os.environ, history(dialogue, mask)):
                    _, packet = turn('mask-after-%s-%s' % (dialogue, mask), conversation)
                assert not any(pace in m['content'] for m in packet), (dialogue, mask, packet)
                seen[dialogue, mask] = assistant(packet)
        kept = 'Travel preference: ' + museums
        # Old rule: once anything was stopped, no earlier reply is used.
        assert kept not in seen['0', 'off'] and kept not in seen['1', 'off'], seen
        # P-3: the reply given only the still-active item is used; every reply that was given the paused item, and the
        # unrecorded one, is not.
        assert kept in seen['1', 'on'], seen
        # Without the dialogue history no reply is read at all (CJ_LIO_ASSISTANT_CONTEXT retired, #2657).
        assert seen['0', 'off'] == seen['0', 'on'] == [], seen
        assert not any(pace in reply for reply in seen['0', 'on'] + seen['1', 'on']), seen
        assert NOT_SHOWN['en'] in seen['1', 'on'], seen
        # P-3 follow-up: each answer with the switch on records which earlier originals and replies its models were
        # given as text (sha256(message_id) only); off, nothing is recorded.
        def context(mid):
            with database.connect(scope) as db:
                rows = db.execute("SELECT e.value FROM cj_message_receipt m JOIN cj_run_event e USING(scope,run_id) "
                                  "WHERE m.scope=%s AND m.message_id=%s AND e.kind='effect_committed' "
                                  "AND e.value LIKE 'lio_context_given:%%'", (scope, mid)).fetchall()
            return [json.loads(value.split(':', 1)[1]) for value, in rows]
        def digests(*mids):
            return sorted(sha256(m.encode()).hexdigest() for m in mids)
        assert context('mask-unrecorded') == [] and context('mask-after-0-off') == [], context('mask-after-0-off')
        order = ['mask-unrecorded', 'mask-both', 'mask-museums-only', 'mask-after-0-off', 'mask-after-0-on',
                 'mask-after-1-off', 'mask-after-1-on']
        expected = {'mask-both': ['mask-unrecorded'], 'mask-museums-only': [],   # nothing was stopped yet; then both withheld
                    'mask-after-0-on': [],   # no reply is read without the dialogue history (#2657)
                    'mask-after-1-on': ['mask-museums-only', 'mask-after-0-on']}
        for mid, replies in expected.items():
            record, = context(mid)
            # No Trip, draft or NEEDS exists in this account: nothing derived was read.
            assert record == dict(memory=True, complete=True, originals=digests(*order[:order.index(mid)]),
                                  replies=digests(*replies), derived=False, trips=[], drafts=[]), (mid, record)
        with database.connect(scope) as db:
            values = [v for v, in db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND value LIKE "
                                              "'lio_context_given:%%'", (scope,)).fetchall()]
        assert len(values) == 4 and not any('mask-' in v or question in v for v in values), values
        # Reminders 618: the worker's connections carry the noting cursor, which marks a RUN that read derived rows.
        from cj_message.lio_context_given import begin, parse_context, running, take
        with database.connect(scope) as db:
            assert type(db.cursor()).__name__.startswith('Noting'), type(db.cursor())
        begin('mask-derived-probe')
        with running('mask-derived-probe'), database.connect(scope) as db:
            db.execute('SELECT 1 FROM cj_message_receipt WHERE scope=%s', (scope,)).fetchall()
        assert parse_context(take('mask-derived-probe', memory=False)).derived is False
    print('PASS P-3 mask: off records nothing and keeps the all-or-nothing rule; on records sha256(item_id) only, '
          'withholds the replies given the paused item (and unrecorded ones) and keeps the reply given only the active item; '
          'records sha256(message_id) of the originals and replies each answer was given as text')
