"""#2647: stored Memory on the new Lio chain, through the real worker, database and erasure.

Signed Lio turns answered by the new chain; only the supplier's wire is canned. One account per case:
- paused: the answer's model call is given the item as the old chain's own Memory message, the registered model input is
  one erasure cleanup recognises as having used the item, and the RUN records the item as given; after the item is
  paused the next answer is not given it.
- erased: after a signed item erasure the registered input of the RUN that used the item is gone and the next answer
  is not given it.
- not-granted: the consent read says no (patched at that read), so nothing is given and the model is told Memory is off.
- unreadable: a byte budget no item fits (#2614), so nothing is given and the model is told not to say none are saved.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import os
from unittest.mock import patch

from fastapi.testclient import TestClient
import psycopg

import lio_projection_pg as projection
import lio_dispatch_concurrency_pg
import dev_auth
from cj_agent.provider import _M4_REQUEST_SENT, DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider
from cj_api.lio_harness.context import MEMORY_LINES
from cj_api.lio_harness.switch import ALLERGY_CARD, SUBJECTS, SWITCH
from cj_api.local_app import ISSUER, load_confirmation_signer, scope_for
from cj_api.local_cleanup import Configuration
from cj_api.local_run_context import load_run_context
from cj_api.local_worker_context import checker_for
from cj_api.real_services import RealServices, RealTools
from cj_cleanup.memory_inputs import consumes_sources
from cj_cleanup.memory_payloads import hold_payloads, hooks
from cj_memory.given import SWITCH as MASK
from cj_memory.manual import ManualPolicy
from cj_memory.typed_api import create_local_typed_app
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_memory_jobs.extraction import CollectionPolicy
from cj_memory_withdrawal.erasure_app import create_erasure_app_v2
from cj_memory_withdrawal.erasure_service import ORDER
from cj_message.lio_plan_memory import MEMORY_PREFIX
from cj_usage.authorization_budget import AuthorizationBudget
from runtime_adapter.contract import encode
import run_worker

QUESTION = 'First time in China, any tips?'
ANSWER = 'Start in one city and leave time for its neighbourhoods and museums.'
PREFERENCE = 'Quiet travel pace, please.'
TAGS = ('paused', 'erased', 'not-granted', 'unreadable', 'card-given', 'card-filtered', 'card-empty', 'card-ng-saved', 'card-ng-empty')
SUBJECT = 'm4-synthetic-harness-memory-'


@patch('asyncio.open_connection', new=lio_dispatch_concurrency_pg.reject_unmocked_connection)
def check(api, _headers, database, auth, _subject, _scope, memory, root):
    signer = load_confirmation_signer(auth)
    audit = []

    class Lines(logging.Handler):
        def emit(self, record):
            message = record.getMessage()
            if message.startswith('LIO_HARNESS_TURN'):
                audit.append(message)

    logging.getLogger('cj_usage.audit').addHandler(Lines(logging.INFO))
    logging.getLogger('cj_usage.audit').setLevel(logging.INFO)
    conninfo = root / 'connection.json'

    def account(tag, configuration):
        subject = SUBJECT + tag
        subjects, scope = frozenset({subject}), scope_for(ISSUER, subject)
        headers = {'Authorization': 'Bearer ' + dev_auth.token(auth, subject, 300), 'Content-Type': 'application/octet-stream'}
        model = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-harness-fixture-only', max_output_tokens=1536),
            AuthorizationBudget(root / ('memory-' + tag), clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc)))
        services = RealServices(model, 'local-harness-fixture-only', subjects, demo_subjects=subjects, national_subjects=subjects)
        tools = RealTools(services, buffered_streaming_subjects=subjects)
        worker = run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth),
            memory_configuration=configuration, tools_configuration=tools, draft_profile='needs-structured.1',
            assembly_planning=True, demo_planning=True, national_planning=True,
            lio_confirmation=signer, lio_memory_enabled=False)

        def turn(mid, question=QUESTION):
            received = api.post('/v2/lio/messages', headers=headers, content=encode(dict(
                version='LIO-message.2', message_id=mid, text=question, locale='en', new_conversation=True)))
            assert received.status_code == 200, received.text
            packets = []

            async def wire(config, raw, guard, observation, *, send_under_fence=None):
                await lio_dispatch_concurrency_pg.confirm_model_write(guard, send_under_fence)
                packets.append(json.loads(raw))
                yield _M4_REQUEST_SENT
                observation['http_status'] = 200
                value = dict(id=mid + '-' + str(len(packets)), model=M4_MODEL,
                             choices=[dict(index=0, delta={'content': ANSWER}, finish_reason='stop')],
                             usage=dict(prompt_tokens=100, completion_tokens=20, total_tokens=120))
                yield ('data: ' + json.dumps(value, ensure_ascii=False) + '\n\ndata: [DONE]\n\n').encode('utf-8')

            environment = {SWITCH: '1', SUBJECTS: json.dumps([subject]), MASK: 'on'}
            audit.clear()
            with patch.dict(os.environ, environment), patch('cj_agent.provider._m4_wire', wire):
                outcome, = worker.process()
            assert outcome.status == 'completed', (tag, mid, outcome)
            assert len(packets) == 1, (tag, mid, len(packets))
            assert len(audit) == 1 and 'outcome=answered intent=general' in audit[0], (tag, mid, audit)
            sent = [m['content'] for m in packets[0]['messages'] if m['role'] == 'user']
            packet = [c for c in sent if c.startswith(MEMORY_PREFIX)]
            note = sent[-1]
            assert note.startswith('[This turn — '), note[:120]
            run_id = worker._binding(worker.messages.query(mid).receipt).run_id
            return packet, note, run_id

        return subject, scope, headers, turn

    def save(headers, item, text=PREFERENCE):
        with TestClient(create_local_typed_app(conninfo_path=conninfo, auth_dir=auth,
                                               configuration=memory.collection)) as manager:
            saved = manager.post('/v2/memories', headers=headers, content=encode(dict(
                version='MEMORY-manual.2', operation_id='save-' + item, item_id=item, subject='self', slot='travel.pace',
                kind='preference', text=text, extent='long_term', occurred_at='synthetic', context=None)))
            assert saved.status_code == 200, saved.text

    def registered(scope, run_id):
        with database.connect(scope) as db:
            return [None if raw is None else bytes(raw) for raw, in db.execute(
                "SELECT input_bytes FROM cj_run_metered_operation WHERE scope=%s AND run_id=%s AND operation_key='model.tool_turn.0'",
                (scope, run_id)).fetchall()]

    def given(scope, run_id):
        with database.connect(scope) as db:
            rows = db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND kind='effect_committed' "
                              "AND value LIKE 'lio_memory_given:%%'", (scope, run_id)).fetchall()
        return [json.loads(value.split(':', 1)[1])['item_sha256'] for value, in rows]

    def assert_given(packet, note):
        assert len(packet) == 1, packet
        items = json.loads(packet[0][len(MEMORY_PREFIX):])['items']
        assert [item['text'] for item in items] == [PREFERENCE], items
        assert MEMORY_LINES['given'] in note and 'nothing on file' not in note, note
        return items

    def assert_told(packet, note, key):
        assert not any(PREFERENCE in content for content in packet), packet
        assert MEMORY_LINES[key] in note, (key, note)
        assert not any(line in note for other, line in MEMORY_LINES.items() if other != key), (key, note)

    # #3326: the card reads only the conversation, so it is made only when Memory is confirmed to hold nothing (review
    # P2-1, 总控 12-18). Before: an item the guard kept from the model left a card that named shellfish and not the saved
    # peanut. Now no card: given, filtered or none. Only the account with nothing saved gets one. Each account has no
    # conversation history; the cards go with CJ_LIO_ALLERGY_NO_GUARANTEE (review P2-2).
    question = 'I am allergic to shellfish. What can we order?'
    for tag, text in (('card-given', PREFERENCE), ('card-filtered', 'I am allergic to peanuts.'), ('card-empty', None)):
        _, scope, headers, turn = account(tag, memory)
        if text is not None:
            save(headers, tag, text)
        with patch.dict(os.environ, {ALLERGY_CARD: '1', 'CJ_LIO_ALLERGY_NO_GUARANTEE': '1', 'CJ_LIO_MEMORY_GUARD': 'on',
                                     'CJ_LIO_MEMORY_STATUS': 'on'}):
            packet, note, run_id = turn('harness-' + tag, question)
        with database.connect(scope) as db:
            shown = db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND kind='effect_committed' "
                               "AND value LIKE 'lio_show:%%'", (scope, run_id)).fetchall()
        if tag == 'card-given':
            assert_given(packet, note)
            assert not shown, shown
        elif tag == 'card-filtered':
            # The guard kept the item from the model; the model's own note still says what it said, the card does not.
            assert not packet and MEMORY_LINES['empty'] in note
            assert not shown, shown
        else:
            assert not packet and MEMORY_LINES['empty'] in note
            (effect,), = shown
            card, = json.loads(effect.split(':', 1)[1])['cards']
            assert card['kind'] == 'ask' and '虾蟹贝类' in card['zh']
    # Not granted (总控 12-18): no card while an item is on file, a card when nothing is. Consent is only a record; what
    # proves there is nothing is the RUN's snapshot.
    for tag, text in (('card-ng-saved', 'I am allergic to peanuts.'), ('card-ng-empty', None)):
        _, scope, headers, turn = account(tag, memory)
        if text is not None:
            save(headers, tag, text)
        with patch.dict(os.environ, {ALLERGY_CARD: '1', 'CJ_LIO_ALLERGY_NO_GUARANTEE': '1', 'CJ_LIO_MEMORY_GUARD': 'on',
                                     'CJ_LIO_MEMORY_STATUS': 'on'}), \
                patch('cj_message.lio_plan_memory._consent_state', lambda worker, binding: False):
            packet, note, run_id = turn('harness-' + tag, question)
        with database.connect(scope) as db:
            shown = db.execute("SELECT value FROM cj_run_event WHERE scope=%s AND run_id=%s AND kind='effect_committed' "
                               "AND value LIKE 'lio_show:%%'", (scope, run_id)).fetchall()
        assert not packet and MEMORY_LINES['not_granted'] in note, (tag, note)
        if text is None:
            (effect,), = shown
            card, = json.loads(effect.split(':', 1)[1])['cards']
            assert card['kind'] == 'ask' and '虾蟹贝类' in card['zh']
        else:
            assert not shown, shown
    print('PASS allergy card only on Memory confirmed empty: not when given, not when the guard filtered it; not granted '
          'only when nothing is on file', flush=True)

    # Paused.
    item = 'harness-memory-paused'
    _, scope, headers, turn = account('paused', memory)
    save(headers, item)
    packet, note, run_id = turn('harness-memory-paused-1')
    stored = assert_given(packet, note)
    raw, = registered(scope, run_id)
    refs = [dict(source_id=stored[0]['source_id'], source_version=stored[0]['source_version'])]
    assert consumes_sources(raw, QUESTION, refs), 'erasure cleanup must see that this input used the item'
    assert given(scope, run_id) == [[sha256(item.encode()).hexdigest()]], given(scope, run_id)
    with TestClient(create_local_typed_app(conninfo_path=conninfo, auth_dir=auth, configuration=memory.collection)) as manager:
        paused = manager.post('/v2/memory-management-actions', headers=headers, content=encode(dict(
            version='MEMORY-management.2', action_id='harness-memory-pause', item_id=item, operation='pause',
            expected_version=1, expected_source_version=1)))
        assert paused.status_code == 200, paused.text
    packet, note, run_id = turn('harness-memory-paused-2')
    assert_told(packet, note, 'empty')
    raw, = registered(scope, run_id)
    assert PREFERENCE.encode() not in raw and not consumes_sources(raw, QUESTION, refs)
    assert given(scope, run_id) == [[]], given(scope, run_id)
    print('PASS new chain + Memory: an active item is given in the old chain\'s message and recorded; paused, the next '
          'answer is not given it', flush=True)

    # Erased.
    item = 'harness-memory-erased'
    subject, scope, headers, turn = account('erased', memory)
    save(headers, item)
    packet, note, run_id = turn('harness-memory-erased-1')
    assert_given(packet, note)
    before, = registered(scope, run_id)
    assert before is not None and PREFERENCE.encode() in before
    registry = root / 'memory-erasure-registry.json'
    registry.write_bytes(encode(dict(version='b-memory-component', stores=[
        dict(id='memory-derived', cleanup_protocol='CLEANUP@1.1'),
        dict(id='checkpoints', objects=[dict(id='run', cleanup_protocol='CLEANUP@1.1')]),
        dict(id='business', objects=[dict(id=t.split('/')[1], cleanup_protocol='CLEANUP@1.1') for t in ORDER if t.startswith('business/')])])))
    options = Configuration({'memory': b'explicit-synthetic-memory-payload-key'}, 'memory', 3600, ORDER, registry)
    slots = frozenset({'travel.pace'})
    policy = CollectionPolicy(frozenset({'self'}), slots, 10, 4096, lambda e: True,
                              lambda entry, rows: any(entry.text == row.text for row in rows))
    manual = ManualPolicy(policy.subjects, slots, frozenset({'long_term'}), frozenset(),
                          datetime.now(timezone.utc) + timedelta(hours=1), lambda c, r: True, lambda c, r: True)
    erasure = create_erasure_app_v2(conninfo_path=conninfo, auth_dir=auth,
        resolve_collection=lambda p: (policy, manual, lambda e: (None, None)), cleanup_configuration=options,
        resolve_backend_hooks=hooks, hold_payloads=hold_payloads, run_context=load_run_context(root / 'meter.json'))
    with TestClient(erasure) as deleting:
        result = deleting.post('/v1/memory-erasures', headers=headers, content=encode(dict(version='MEMORY-ERASURE@1',
            action_id='harness-memory-delete', item_id=item, expected_version=1, derived_range='owned_trip_derived_scope')))
        assert result.status_code == 200 and result.json()['result']['online_status'] == 'complete', result.text
    assert registered(scope, run_id) == [None], 'the registered input that held the item must be cleared'
    with psycopg.connect(**json.loads(conninfo.read_text())) as owner:
        assert owner.execute('SELECT count(*) FROM cj_memory_item WHERE scope=%s', (scope,)).fetchone() == (0,)
    packet, note, run_id = turn('harness-memory-erased-2')
    assert not any(PREFERENCE in content for content in packet), packet
    assert MEMORY_LINES['given'] not in note, note
    raw, = registered(scope, run_id)
    assert PREFERENCE.encode() not in raw
    print('PASS new chain + Memory: a signed item erasure clears the registered input of the RUN that used it, and the '
          'next answer is not given it', flush=True)

    # Not granted: the consent read is the worker's own and is tested with it; here it answers no.
    _, scope, headers, turn = account('not-granted', memory)
    save(headers, 'harness-memory-not-granted')
    with patch.dict(os.environ, {'CJ_LIO_MEMORY_GUARD': 'on', 'CJ_LIO_MEMORY_STATUS': 'on'}), \
            patch('cj_message.lio_plan_memory._consent_state', lambda worker, binding: False):
        packet, note, run_id = turn('harness-memory-not-granted-1')
    assert_told(packet, note, 'not_granted')
    raw, = registered(scope, run_id)
    assert PREFERENCE.encode() not in raw
    assert given(scope, run_id) == [[]], given(scope, run_id)
    print('PASS new chain + Memory: without consent nothing is given and the model is told Memory is off', flush=True)

    # Unreadable: the item exists and does not fit the byte budget, so the RUN has Memory it cannot hand over.
    subject = SUBJECT + 'unreadable'
    profile = dict(subjects=['self'], slots={'travel.pace': dict(kind='preference', collection_allowed=True, semantic_resolved=True)},
                   extents=['long_term'], context_ids=[])
    tight = TypedRuntimeConfiguration.from_bytes(encode(dict(version='local-memory-run.2',
        collection=dict(version='local-memory-typed.1', collection=dict(version='local-memory-policy.1',
            expires_at='2099-01-01T00:00:00Z', profiles={subject: profile}), travel_contexts={subject: []}),
        selections={subject: dict(subject='self', slots=['travel.pace'], max_bytes=100)})))
    _, scope, headers, turn = account('unreadable', tight)
    save(headers, 'harness-memory-unreadable')
    packet, note, run_id = turn('harness-memory-unreadable-1')
    assert_told(packet, note, 'withheld')
    raw, = registered(scope, run_id)
    assert PREFERENCE.encode() not in raw
    print('PASS new chain + Memory: Memory that cannot be handed over is withheld and the model is told not to say none '
          'is saved', flush=True)


def main():
    harness = projection.harness
    with patch.object(lio_dispatch_concurrency_pg, 'check_dispatch', check), \
         patch.object(harness, 'exercise', lambda auth, config: projection.exercise(
             auth.parent / 'lio-harness-memory', config, dispatch_check=True, extra_subjects=[SUBJECT + tag for tag in TAGS])):
        harness.main()


if __name__ == '__main__':
    main()
