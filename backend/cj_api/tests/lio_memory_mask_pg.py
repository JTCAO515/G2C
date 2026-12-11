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
        check_account_mask(headers, database, auth, scope, manager, root)
    print('PASS P-3 mask: off records nothing and keeps the all-or-nothing rule; on records sha256(item_id) only, '
          'withholds the replies given the paused item (and unrecorded ones) and keeps the reply given only the active item; '
          'records sha256(message_id) of the originals and replies each answer was given as text')


def check_account_mask(headers, database, auth, scope, manager, root):
    """#3016 (P-3 1.2): read_mask weighs the whole account, over the real tables.

    Account A (this one) gets MAX_SCAN messages over 40 conversations, each with a RUN of ~20 reply chunks and its
    records (half like the old chain, with a Memory record; half like the new chain, context only), and in them: the
    origin of A's really paused item (mask-pace), an erased original, replies of other conversations that saw them or
    a reply that did, and two replies without a complete record (one taken before the first stop, one after).
    Account B (projection-foreign) gets the very same message ids, conversations, sequences and inputs (so the same
    fence digests and message digests) with stops of its own. Each account's mask is read through the restricted role
    and again through a role that bypasses row security: equal, so only the statements' own scope conditions keep the
    accounts apart. The rows are written by the cluster's owner with triggers off (synthetic: the reply texts are
    never read here). Timings are printed. One message past MAX_SCAN: each conversation is weighed on its own, as
    before #3016 (B1 of #3023): the erased original still dropped, the origin still masked, and a record naming
    another conversation not trusted."""
    from contextlib import contextmanager
    from datetime import datetime, timedelta, timezone
    import statistics
    import time
    from types import SimpleNamespace
    import psycopg
    import dev_auth
    from cj_api import lio_memory_mask
    from cj_api.local_app import ISSUER, RUN_RETENTION, scope_for
    from cj_memory.given import GIVEN_EFFECT, item_digest
    from cj_message.lio_context_given import CONTEXT_EFFECT, message_digest

    config = json.loads((root / 'connection.json').read_text())
    other = scope_for(ISSUER, 'projection-foreign')
    other_headers = dict(headers, Authorization='Bearer ' + dev_auth.token(auth, 'projection-foreign', 30))

    class Unfenced:
        """The same statements on the cluster's owner, which bypasses row security."""
        @contextmanager
        def connect(self, owner):
            with psycopg.connect(**config) as connection:
                yield connection

    def given(*items):
        return GIVEN_EFFECT + json.dumps(dict(complete=True, item_sha256=[item_digest(i) for i in items]),
                                         separators=(',', ':'), sort_keys=True)

    def seen(*mids, replies=(), memory=False, complete=True):
        return CONTEXT_EFFECT + json.dumps(dict(memory=memory, originals=sorted(message_digest(x) for x in mids),
                                                replies=sorted(message_digest(x) for x in replies), derived=False,
                                                trips=[], drafts=[], complete=complete),
                                           separators=(',', ':'), sort_keys=True)

    base = datetime.now(timezone.utc) + timedelta(hours=1)
    sequences, placed = {}, {}

    def message(mid, conversation, records, at):
        sequence = sequences[conversation] = sequences.get(conversation, 0) + 1
        placed[mid] = dict(conversation_id=conversation, generation='g1', message_id=mid, sequence=sequence,
                           input_sha256=sha256(mid.encode()).hexdigest())
        return mid, placed[mid], records, base + timedelta(seconds=at)

    def write(owner, messages):
        receipts, runs, events = [], [], []
        for mid, ref, records, taken in messages:
            run = 'run-' + mid
            receipts.append((owner, mid, ref['conversation_id'], ref['generation'], ref['sequence'], run,
                             ref['input_sha256'], b'{}'))
            values = [('started', '')] + [('text_delta', 'Synthetic reply part %d. ' % i) for i in range(20)] + \
                     [('effect_committed', value) for value in records] + [('completed', '')]
            runs.append((owner, run, ref['conversation_id'], ref['generation'], mid, ref['sequence'], len(values),
                         taken + RUN_RETENTION))
            events += [(owner, run, i, 'e%d' % i, kind, value) for i, (kind, value) in enumerate(values, 1)]
        with psycopg.connect(**config) as connection:
            connection.execute('SET session_replication_role = replica')
            with connection.cursor() as cursor:
                cursor.executemany('INSERT INTO cj_message_receipt(scope,message_id,conversation_id,generation,sequence,'
                                   'run_id,input_sha256,raw_input) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)', receipts)
                cursor.executemany("INSERT INTO cj_run_record(scope,run_id,conversation_id,generation,message_id,"
                                   "message_sequence,status,event_sequence,expires_at) "
                                   "VALUES (%s,%s,%s,%s,%s,%s,'completed',%s,%s)", runs)
                cursor.executemany('INSERT INTO cj_run_event(scope,run_id,sequence,event_id,kind,value) '
                                   'VALUES (%s,%s,%s,%s,%s,%s)', events)

    def stop(owner, item, origins=(), fenced=()):
        with psycopg.connect(**config) as connection:
            connection.execute('SET session_replication_role = replica')
            if origins:
                connection.execute('INSERT INTO cj_memory_history_origin(scope,source_id,item_id,job_id,attempt_id,'
                                   'origin_refs) VALUES (%s,%s,%s,%s,%s,%s)',
                                   (owner, 'acct-source-' + item, item, 'acct-job', 'acct-attempt',
                                    json.dumps([placed[mid] for mid in origins])))
            for mid in fenced:
                connection.execute("INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256,"
                                   "original_input_sha256) VALUES (%s,'message',%s,%s)",
                                   (sha256(owner.encode()).hexdigest(), lio_memory_mask.ref_digest(placed[mid]),
                                    placed[mid]['input_sha256']))

    def count(owner):
        with psycopg.connect(**config) as connection:
            return connection.execute('SELECT count(*) FROM cj_message_receipt WHERE scope=%s', (owner,)).fetchone()[0]

    def binding(owner, run='run-acct-now', conversation='acct-c00'):
        return SimpleNamespace(scope=owner, run_id=run, conversation_id=conversation, generation='g1',
                               message_sequence=10 ** 6)

    # Account A: MAX_SCAN messages besides the current one, the earlier real turns of this check included.
    museums = item_digest('mask-museums')
    assert museums and given('mask-museums')
    bulk, timeline, clock = [], [], iter(range(10 ** 6))

    def add_bulk(n):
        for _ in range(n):
            mid = 'acct-bulk-%04d' % len(bulk)
            old_chain = len(bulk) % 2 == 0
            records = ([given('mask-museums')] if old_chain else []) + [
                seen(*bulk[-20:], replies=bulk[-8:], memory=old_chain)]
            timeline.append(message(mid, 'acct-c%02d' % (len(bulk) % 40), records, next(clock)))
            bulk.append(mid)

    special = [('acct-incomplete-before', 'acct-c07', lambda: [given('mask-museums'), seen(complete=False)]),
               ('acct-origin', 'acct-c01', lambda: [given('mask-museums'), seen(*bulk[-3:], memory=True)]),
               ('acct-erased', 'acct-c02', lambda: [given('mask-museums'), seen(*bulk[-3:], memory=True)])]
    later = [('acct-saw-origin', 'acct-c03', lambda: [seen('acct-origin', *bulk[-5:])]),
             ('acct-saw-erased', 'acct-c04', lambda: [seen('acct-erased')]),
             ('acct-spread', 'acct-c05', lambda: [seen(*bulk[-2:], replies=['acct-saw-origin'])]),
             ('acct-clean', 'acct-c06', lambda: [seen(*bulk[-5:], replies=bulk[-2:])]),
             ('acct-incomplete-after', 'acct-c08', lambda: [given('mask-museums'), seen(complete=False)])]
    existing = count(scope)
    add_bulk(100)
    timeline += [message(mid, conversation, records(), next(clock)) for mid, conversation, records in special]
    add_bulk(100)
    timeline += [message(mid, conversation, records(), next(clock)) for mid, conversation, records in later]
    add_bulk(lio_memory_mask.MAX_SCAN - existing - len(timeline))
    timeline.append(message('acct-now', 'acct-c00', [], next(clock)))
    write(scope, timeline)
    stop(scope, 'mask-pace', origins=['acct-origin'], fenced=['acct-erased'])
    assert count(scope) == lio_memory_mask.MAX_SCAN + 1, (count(scope), existing)
    specials = [mid for mid, _, _ in special + later]
    window = [placed[mid] for mid in specials + bulk[-30:]]
    expected = dict(dropped={'acct-erased'}, masked={'acct-origin'},
                    withheld={'acct-origin', 'acct-erased', 'acct-saw-origin', 'acct-saw-erased', 'acct-spread',
                              'acct-incomplete-after'})

    def decided(db, owner, refs):
        mask = lio_memory_mask.read_mask(db, binding(owner), refs)
        assert mask is not None, owner
        return dict(dropped=set(mask.dropped), masked=set(mask.masked), withheld=set(mask.withheld))

    alone = decided(database, scope, window)
    assert alone == expected, alone

    # Account B: the same ids, conversations, sequences and inputs. B saves and pauses an item of its own; its origin
    # and an erased original are B's acct-clean; B's acct-clean reply was given the paused item.
    saved = manager.post('/v2/memories', headers=other_headers, content=encode(dict(
        version='MEMORY-manual.2', operation_id='save-acct-b-x', item_id='acct-b-x', subject='self', slot='travel.pace',
        kind='preference', text='Slow mornings, please.', extent='long_term', occurred_at='synthetic', context=None)))
    assert saved.status_code == 200, saved.text
    paused = manager.post('/v2/memory-management-actions', headers=other_headers, content=encode(dict(
        version='MEMORY-management.2', action_id='acct-b-pause', item_id='acct-b-x', operation='pause',
        expected_version=1, expected_source_version=1)))
    assert paused.status_code == 200, paused.text
    b_records = {'acct-origin': [given(), seen()], 'acct-erased': [given(), seen()],
                 'acct-saw-origin': [given(), seen('acct-origin')], 'acct-saw-erased': [given(), seen('acct-erased')],
                 'acct-spread': [given(), seen(replies=['acct-saw-origin'])], 'acct-clean': [given('acct-b-x'), seen()],
                 'acct-incomplete-before': [given(), seen(complete=False)],
                 'acct-incomplete-after': [given(), seen(complete=False)]}
    write(other, [(mid, placed[mid], b_records[mid], taken) for mid, _, _, taken in timeline if mid in b_records])
    stop(other, 'acct-b-x', origins=['acct-clean'], fenced=['acct-clean'])
    b_window = [placed[mid] for mid in specials]
    b_expected = dict(dropped={'acct-clean'}, masked=set(), withheld={'acct-clean', 'acct-incomplete-after'})
    for db in (database, Unfenced()):
        assert decided(db, scope, window) == alone, 'B reached A'
        assert decided(db, other, b_window) == b_expected, decided(db, other, b_window)
    print('PASS #3016 account mask on PG: another conversation\'s erased original and stopped origin withhold the replies '
          'that saw them (and a reply that saw one of those), a reply without a complete record keeps the account '
          'cutoff; two accounts with the same ids stay apart, through the restricted role and without row security',
          flush=True)

    # Timings at MAX_SCAN (the restricted role, as the worker reads it).
    def timed(refs, runs=7):
        laps = []
        for _ in range(runs):
            started = time.perf_counter()
            assert lio_memory_mask.read_mask(database, binding(scope), refs) is not None
            laps.append((time.perf_counter() - started) * 1000)
        return statistics.median(laps), max(laps)

    with psycopg.connect(**config) as connection:
        events = connection.execute('SELECT count(*) FROM cj_run_event WHERE scope=%s', (scope,)).fetchone()[0]
    median, worst = timed(window)
    print(f'PERF #3016 read_mask messages={lio_memory_mask.MAX_SCAN} conversations=40+ events={events} '
          f'refs={len(window)} median_ms={median:.1f} max_ms={worst:.1f}', flush=True)
    # One past MAX_SCAN (B1 of #3023): each conversation weighed on its own, as the callers hand them (one call per
    # conversation), as before #3016. The erased original is still dropped and the origin masked. A record naming
    # another conversation is not trusted (no Memory record: the account stopped something, so withheld): acct-saw-erased
    # (it saw c02's erased original; weighed within c04 nothing else would tell), acct-saw-origin, acct-spread and
    # acct-clean (stricter than the account, as before #3016, when such a RUN was recorded incomplete). The two old-chain
    # replies without a complete context record keep their own conversation's cutoff (none there): used, as before.
    add_bulk(1)
    write(scope, timeline[-1:])
    within_expected = dict(dropped={'acct-erased'}, masked={'acct-origin'},
                           withheld={'acct-origin', 'acct-erased', 'acct-saw-origin', 'acct-saw-erased', 'acct-spread',
                                     'acct-clean'})

    def within(db):
        result, laps = dict(dropped=set(), masked=set(), withheld=set()), []
        for mid in specials:
            started = time.perf_counter()
            mask = lio_memory_mask.read_mask(db, binding(scope, conversation=placed[mid]['conversation_id']),
                                             [placed[mid]])
            laps.append((time.perf_counter() - started) * 1000)
            assert mask is not None and mask.within_conversation is True, mid
            for name in result:
                result[name] |= set(getattr(mask, name))
        return result, statistics.median(laps)

    for db in (database, Unfenced()):
        result, median = within(db)
        assert result == within_expected, result
    # And the account itself, read as the old chain's caller reads it (its own conversation): marked as well.
    assert lio_memory_mask.read_mask(database, binding(scope), window).within_conversation is True
    print(f'PASS #3016 past MAX_SCAN read_mask weighs each conversation as before #3016: erased original dropped, origin '
          f'masked, a record naming another conversation not trusted (median {median:.1f} ms per conversation)',
          flush=True)
    # Scaling, for the choice of MAX_SCAN: three times as many messages.
    first = len(timeline)
    add_bulk(2 * lio_memory_mask.MAX_SCAN)
    write(scope, timeline[first:])
    original = lio_memory_mask.MAX_SCAN
    lio_memory_mask.MAX_SCAN = 10 * original
    try:
        assert decided(database, scope, window) == alone
        median, worst = timed(window, runs=5)
    finally:
        lio_memory_mask.MAX_SCAN = original
    print(f'PERF #3016 read_mask messages={count(scope) - 1} median_ms={median:.1f} max_ms={worst:.1f}', flush=True)
