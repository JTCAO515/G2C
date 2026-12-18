"""#3029: the one-off recovery of the 5 stuck Hong Kong memory erasures, on a fresh restricted PG.

scripts/pg_suites.py memory_erasure_recover. deploy/hk/memory_erasure_recover_select.py (A, the cluster superuser plays
the HK operator) and deploy/hk/memory_erasure_recover_tool.py (B, the local cleanup Runtime: login cj_local_cleanup,
the image's own hooks) run in process against real data made by the real producer, worker and signed deletion API.

The 12-09 shape: five accounts, one deletion each, made with the S21 registry text (rebuilt byte for byte from the
current file: the #2643 lines removed, sha256 asserted) while memory_payload_plan.read_plan raises Denied, as S21's
comparison did on Hong Kong inputs: the POST answers 503, business/message stays in_progress with no result row and no
later step. Then the tool runs with the S24 (the pinned image's) registry:

  refusals, each leaving every key table byte-identical: whitelist one short, one extra, one replaced, a duplicate;
  current registry with one difference more, one less, or another key of checkpoints/run; payload barrier held
  (exit 3); the App POST under S22 (503, nothing changes) and GET (in_progress)
  dry run: read only (also with default_transaction_read_only=on), counts later equal to what is deleted
  unlocked dry-run predicates refuse what require_intent refuses (tampered request digest, blocked, unknown)
  faults: (c) checkpoints/run hook fails after its UPDATEs -> rolled back, no result row, inputs intact; rerun takes
  the protocol exception; (b) receipt lost after the hook committed -> rerun reconciles, the hook is not run again and
  nothing more is deleted; (i) stop before metadata after authority confirmed (pending), and again inside the metadata
  hook (in_progress, no result) -> reruns finish
  result: 8 steps confirmed for all five, items/sources/manifests/related inputs gone, registry_bytes and blocked
  unchanged, fence action rows unchanged
  afterwards: (h) another stuck memory erasure outside the whitelist -> counted outside, execute refused, untouched;
  (f) blocked (S22 audit) or unknown (S21-style retry reconcile) in the whitelist -> refused, untouched.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts'), str(ROOT / 'backend/memory_jobs/tests')]
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from cj_api.local_background import LocalBackgroundHost  # noqa: E402
from cj_api.local_cleanup import Configuration, Runtime  # noqa: E402
from cj_api.local_run_context import load_run_context  # noqa: E402
from cj_cleanup import memory_payloads  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import Denied, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.memory_barrier import hold_payloads  # noqa: E402
from cj_cleanup.memory_payloads import hooks as payload_hooks  # noqa: E402
from cj_cleanup.metadata_hook import MetadataHook  # noqa: E402
from cj_cleanup.registry import freeze_controls  # noqa: E402
from cj_cleanup.store import Store, require_intent  # noqa: E402
from cj_memory.manual import ManualPolicy  # noqa: E402
from cj_memory.typed_api import create_local_typed_app  # noqa: E402
from cj_memory.typed_runtime import TypedRuntimeConfiguration  # noqa: E402
from cj_memory_jobs.collection_app import create_collection_app  # noqa: E402
from cj_memory_jobs.extraction import CollectionPolicy  # noqa: E402
from cj_memory_jobs.producer import IncrementalProducer, ProducerHost  # noqa: E402
from cj_memory_jobs.worker_adapter import MemoryCollectionAdapterV2  # noqa: E402
from cj_memory_withdrawal.account_cleanup import account_hooks  # noqa: E402
from cj_memory_withdrawal.association_reader import AssociationReader  # noqa: E402
from cj_memory_withdrawal.erasure_app import create_erasure_app_v2  # noqa: E402
from cj_memory_withdrawal.erasure_command import VERSION  # noqa: E402
from cj_memory_withdrawal.erasure_service import ORDER  # noqa: E402
from cj_memory_withdrawal import item_cleanup  # noqa: E402
from cj_run.background import BackgroundJobsV2  # noqa: E402
from cj_run.background_store import JobRequest  # noqa: E402
from deploy.hk import memory_erasure_recover_select as select_tool  # noqa: E402
from deploy.hk import memory_erasure_recover_tool as tool  # noqa: E402
import dev_auth  # noqa: E402
import local_run_context  # noqa: E402
import run_worker  # noqa: E402
from erasure_stop_context_pg import hong_kong_shape  # noqa: E402
from producer_background_pg import Observed  # noqa: E402

ACTORS = ('rec-alice', 'rec-bob', 'rec-carol', 'rec-dave', 'rec-erin')
VERSIONS = ('CLEANUP@1.0', 'CLEANUP@1.1')
KEY_TABLES = ('cj_cleanup_operation', 'cj_cleanup_step', 'cj_cleanup_domain_result', 'cj_cleanup_request',
              'cj_memory_scope', 'cj_memory_item', 'cj_memory_source', 'cj_memory_operation',
              'cj_memory_item_span', 'cj_memory_deletion_record',
              'cj_memory_erasure_manifest', 'cj_memory_erasure_fence', 'cj_memory_history_origin',
              'cj_memory_history_job', 'cj_memory_history_candidate_action', 'cj_memory_management_action',
              'cj_run_payload_erasure', 'cj_run_record', 'cj_run_step_usage', 'cj_run_metered_operation',
              'cj_run_background_job', 'cj_message_delivery', 'cj_message_trip_reference',
              'cj_message_edit_reference', 'cj_trip_scoped_result', 'cj_trip_proposal', 'cj_run_event')
INPUTS = (('cj_run_record', 'usage_input_bytes'), ('cj_run_step_usage', 'input_bytes'),
          ('cj_run_metered_operation', 'input_bytes'))


def s21_registry(s22):
    """S21's backend/storage-registry.json from S22's: the four #2643 lines out, one comma back (sha256 asserted)."""
    out = []
    for line in s22.split(b'\n'):
        stripped = line.lstrip()
        if stripped.startswith((b'"lio_memory_given effect', b'"lio_context_given effect', b'"memory_given": ',
                                b'"context_given": ')):
            if stripped.startswith(b'"lio_memory_given effect'):
                out[-1] = out[-1].rstrip(b',')
            continue
        out.append(line)
    raw = b'\n'.join(out)
    assert sha256(raw).hexdigest() == tool.S21_REGISTRY_SHA256
    return raw


def digest(config):
    """count and md5 of every key table, row text ordered: 'byte for byte unchanged' means this is equal."""
    with psycopg.connect(**config) as conn:
        return {table: conn.execute(f'SELECT count(*),md5(coalesce(string_agg(t::text,chr(10) ORDER BY t::text),\'\')) '
                                    f'FROM {table} t').fetchone() for table in KEY_TABLES}


def ok(response):
    assert response.status_code == 200, (response.status_code, response.text)
    return response.json()


class World:
    pass


def build(root, path):
    """Five accounts with real runs; one memory item of each is the one the traveller deletes."""
    w = World()
    w.path, w.config = path, json.loads(path.read_text())
    auth = root / 'auth'
    dev_auth.init(auth, ACTORS)
    now = int(time.time())
    quota = root / 'quota.json'
    quota.write_bytes(encode(dict(version='CJ-LOCAL-RUN@2', history=[], current=dict(meter=dict(
        unit='provider_call', budget=50, period_start=now - 60, period_end=now + 3600, max_steps=20, max_tools=10,
        max_output=40000, max_seconds=600), output_limits=dict(model=4000, tool=4000, memory=4000)))))
    w.run = run = load_run_context(quota)
    for who in ACTORS:
        local_run_context.provision_budget(path, run, who)
    tokens = {who: dev_auth.token(auth, who, 60) for who in ACTORS}
    w.headers = {who: {'Authorization': 'Bearer ' + tokens[who], 'Content-Type': 'application/octet-stream'}
                 for who in ACTORS}
    kinds = {'diet.spicy': 'preference', 'mobility.fact': 'fact'}
    slots = frozenset(kinds)
    extraction = CollectionPolicy(frozenset({'self'}), slots, 5, 4096, lambda e: True,
                                  lambda e, rows: all(e.text == r.text for r in rows))
    deadline = datetime.now(timezone.utc) + timedelta(hours=2)
    memory = ManualPolicy(extraction.subjects, slots, frozenset({'long_term'}), frozenset(), deadline,
                          lambda c, r: True, lambda c, r: True)
    w.resolve = resolve = lambda p: (extraction, memory, lambda e: (None, None))
    app = create_collection_app(conninfo_path=path, auth_dir=auth, run_context=run, resolve_collection=resolve)
    host = app.state.memory_history
    w.database, w.auth = host.database, auth
    profile = dict(subjects=['self'], slots={k: dict(kind=v, collection_allowed=True, semantic_resolved=True)
                                             for k, v in kinds.items()}, extents=['long_term'], context_ids=[])
    config = TypedRuntimeConfiguration.from_bytes(encode(dict(version='local-memory-run.2', collection=dict(
        version='local-memory-typed.1', collection=dict(version='local-memory-policy.1', expires_at=deadline.isoformat(),
                                                        profiles={a: profile for a in ACTORS}),
        travel_contexts={a: [] for a in ACTORS}), selections={a: dict(subject='self', slots=sorted(slots),
                                                                      max_bytes=32768) for a in ACTORS})))
    jobs = BackgroundJobsV2(database=host.database, boundary=host.boundary,
                            collection=MemoryCollectionAdapterV2(host.service), max_payload_bytes=262144)
    records = []

    def submit(token, jid, attempt, query, data):
        result = jobs.prepare(token, JobRequest(jid, attempt, query, None, data))
        records.append(result)
        return result
    producer = IncrementalProducer(host.service, submit, max_payload_bytes=262144, max_conversations=100)
    combined = ProducerHost(producer, lambda: [dev_auth.token(auth, a, 5) for a in ACTORS],
                            LocalBackgroundHost(jobs, auth))
    model = Observed()

    def send(client, who, cid, mid, text, sequence=0, generation=None):
        head = ok(client.put('/v1/conversations', params={'conversation_id': cid}, headers=w.headers[who]))
        return ok(client.post('/v1/messages', content=encode(dict(
            version='MESSAGE-send.1', conversation_id=cid, message_id=mid, text=text, trip_id=None,
            creation_intent='none', expected_generation=generation or head['generation'],
            expected_sequence=sequence)), headers=w.headers[who]))

    def work():
        outcomes = run_worker.run_once(host.database, model, auth, memory_configuration=config,
                                       background_jobs=combined)
        assert all(r.status == 'completed' for r in outcomes), outcomes
    alice = ACTORS[0]
    with hong_kong_shape('history'), TestClient(app) as client:
        first = send(client, alice, 'history', 'spicy', 'No spicy food')
        head = first['receipt']['generation']
        send(client, alice, 'history', 'height', 'My height is 170 cm', sequence=1, generation=head)
        ok(client.post('/v3/memory-history-actions', content=encode(dict(
            version='MEMORY-HISTORY@1', action_id='enable-history', operation='enable', conversation_id='history',
            expected_generation=head, expected_epoch=0, expected_source_version=0)), headers=w.headers[alice]))
        work()
        assert len(model.extractions) == 1 and len(records) == 1
        with TestClient(create_local_typed_app(conninfo_path=path, auth_dir=auth,
                                               configuration=config.collection)) as manual:
            for who in ACTORS[1:]:
                for slot, kind in kinds.items():
                    ok(manual.post('/v2/memories', content=encode(dict(
                        version='MEMORY-manual.2', operation_id=who + '-' + slot, item_id=who + '-' + slot,
                        subject='self', slot=slot, kind=kind, text=who + ' keeps ' + slot, extent='long_term',
                        context=None, occurred_at='date unknown')), headers=w.headers[who]))
        for who in ACTORS:
            send(client, who, 'question', 'question-' + who, 'What preferences have I saved?')
            work()
            assert model.answers[-1]['items'], who
    w.items = {}
    for who in ACTORS:
        with host.database.connect(scope_for(ISSUER, who)) as conn:
            for slot in kinds:
                w.items[who, slot] = conn.execute('SELECT item_id,version FROM cj_memory_item WHERE slot=%s',
                                                  (slot,)).fetchone()
            # #3084: the history item has no positions. Each other selected item has two.
            # A position on another item in the same scope must survive.
            positions = [(w.items[who, 'mobility.fact'][0], 0, 0, 4)]
            if who != alice:
                selected = w.items[who, 'diet.spicy'][0]
                positions.extend([(selected, 0, 0, 4), (selected, 1, 5, 16)])
            for item, ordinal, start, end in positions:
                inserted = conn.execute("""
                    INSERT INTO cj_memory_item_span
                        (scope, item_id, ordinal, conversation_id, generation, sequence,
                         message_id, input_sha256, "start", "end")
                    SELECT scope, %s, %s, conversation_id, generation, sequence, message_id, input_sha256, %s, %s
                    FROM cj_message_receipt WHERE scope=%s AND message_id=%s
                    """, (item, ordinal, start, end, scope_for(ISSUER, who), 'question-' + who))
                assert inserted.rowcount == 1
    with psycopg.connect(**w.config) as audit:
        for who in ACTORS:
            copies = sum(audit.execute(f'SELECT count(*) FROM {t} WHERE scope=%s AND {c} IS NOT NULL',
                                       (scope_for(ISSUER, who),)).fetchone()[0] for t, c in INPUTS)
            assert copies > 0, who
    # Frozen copies of the registries: later schema changes edit backend/storage-registry.json, the recovery tool stays on
    # the pinned image (S24, #3304). The image's registry is `current`; S21's text is S22's with the four #2643 lines out.
    s22 = (Path(__file__).parent / 'fixtures/s22-storage-registry.json').read_bytes()
    assert sha256(s22).hexdigest() == tool.S22_REGISTRY_SHA256, 'main changed the registry: review #3029 again'
    current = (Path(__file__).parent / 'fixtures/s24-storage-registry.json').read_bytes()
    assert sha256(current).hexdigest() == tool.S24_REGISTRY_SHA256, 'main changed the registry: review #3029 again'
    w.s21_path, w.s22_path, w.current_path = root / 's21-registry.json', root / 's22-registry.json', root / 's24-registry.json'
    w.s21_path.write_bytes(s21_registry(s22))
    w.s22_path.write_bytes(s22)
    w.current_path.write_bytes(current)
    w.inventory = tuple(sorted(tool._leaves(tool._document(current))))
    assert w.inventory == tuple(sorted(tool._leaves(tool._document(w.s21_path.read_bytes()))))
    w.s21 = freeze_controls(w.s21_path.read_bytes(), w.inventory, versions=VERSIONS)
    w.s22 = freeze_controls(s22, w.inventory, versions=VERSIONS)
    w.current = freeze_controls(current, w.inventory, versions=VERSIONS)
    return w


def configuration(w, registry_path, inventory=None):
    # The Hong Kong assembly's shape: control records, account hooks, the full leaf inventory (no gaps). `inventory`:
    # another image's (erasure_recover_s20_pg.py makes the operations with S20's).
    return Configuration({'hk': b'recover-synthetic-cleanup-key-only'}, 'hk', 3600, inventory or w.inventory,
                         registry_path, extra_hooks=account_hooks, control_records=True)


def erasure_app(w, registry_path, inventory=None):
    return create_erasure_app_v2(conninfo_path=w.path, auth_dir=w.auth, resolve_collection=w.resolve,
                                 cleanup_configuration=configuration(w, registry_path, inventory),
                                 resolve_backend_hooks=payload_hooks, hold_payloads=hold_payloads, run_context=w.run)


def action(w, who, slot, name):
    iid, version = w.items[who, slot]
    return encode(dict(version=VERSION, action_id=name, item_id=iid, expected_version=version,
                       derived_range='owned_trip_derived_scope'))


def stuck(w, client, who, slot, name):
    """The 12-09 failure: business/message intent committed, then the hook's comparison refuses -> rollback, 503."""
    def refuse(*args, **kwargs):
        raise Denied('original current instruction differs')
    with patch.object(memory_payloads, 'read_plan', refuse):
        response = client.post('/v1/memory-erasures', content=action(w, who, slot, name), headers=w.headers[who])
    assert response.status_code == 503 and response.json()['error']['code'] == 'ERASURE_OUTCOME_UNKNOWN', response.text


def select(w):
    with psycopg.connect(**w.config, autocommit=True) as db:
        return json.dumps(select_tool.select(db))


class ReadOnlyRuntime(Runtime):
    def connect(self):
        return psycopg.connect(**dict(self.database.conninfo, user='cj_local_cleanup',
                                      options='-c default_transaction_read_only=on'))


IMAGE = 'sha256:' + 'e' * 64   # the running api image id (API_IMAGE) in these runs


def recover(w, arguments, *, current=None, runtime_type=Runtime):
    runtime = runtime_type(w.database, configuration(w, w.current_path), scope_for)
    return tool.run(runtime, current or runtime.registry(), select(w), arguments, image=IMAGE)


def execute(whitelist, image=IMAGE):
    return dict(mode='execute', whitelist=list(whitelist), image=image)


def refused(w, arguments, reason, **kw):
    before = digest(w.config)
    code, value = recover(w, arguments, **kw)
    assert (code, value['result']) == (1, tool.RESULT_REFUSED), value
    assert reason in value['reason'], (reason, value)
    assert digest(w.config) == before
    return value


def operations(w):
    """(subject digest, operation id, scope) of every memory cleanup, by scope."""
    with psycopg.connect(**w.config) as conn:
        rows = conn.execute("SELECT subject_digest,operation_id,plan_bytes,registry_bytes,blocked "
                            "FROM cj_cleanup_operation WHERE purpose='memory'").fetchall()
    return rows


def scope_state(w, scope):
    """What the hooks delete or keep, per table, for one scope (counts only)."""
    trip = 't' + sha256(scope.encode()).hexdigest()[:40]
    owner = sha256(scope.encode()).hexdigest()
    with psycopg.connect(**w.config) as conn:
        q = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
        value = {t + '.' + c: q(f'SELECT count(*) FROM {t} WHERE scope=%s AND {c} IS NOT NULL', scope) for t, c in INPUTS}
        value.update(
            jobs=q('SELECT count(*) FROM cj_run_background_job WHERE scope=%s AND input_bytes IS NOT NULL', scope),
            proofs_run=q("SELECT count(*) FROM cj_run_payload_erasure WHERE owner_digest=%s AND kind='run'", owner),
            proofs=q('SELECT count(*) FROM cj_run_payload_erasure WHERE owner_digest=%s', owner),
            items=q('SELECT count(*) FROM cj_memory_item WHERE scope=%s', scope),
            spans=q('SELECT count(*) FROM cj_memory_item_span WHERE scope=%s', scope),
            deletion_records=q('SELECT count(*) FROM cj_memory_deletion_record WHERE scope=%s', scope),
            completed=q('SELECT count(completed_at) FROM cj_memory_deletion_record WHERE scope=%s', scope),
            sources=q('SELECT count(*) FROM cj_memory_source WHERE scope=%s', scope),
            operations=q('SELECT count(*) FROM cj_memory_operation WHERE scope=%s', scope),
            manifests=q('SELECT count(*) FROM cj_memory_erasure_manifest WHERE scope=%s', scope),
            origins=q('SELECT count(*) FROM cj_memory_history_origin WHERE scope=%s', scope),
            history_jobs=q('SELECT count(*) FROM cj_memory_history_job WHERE scope=%s', scope),
            candidate_actions=q('SELECT count(*) FROM cj_memory_history_candidate_action WHERE scope=%s', scope),
            management=q('SELECT count(*) FROM cj_memory_management_action WHERE scope=%s', scope),
            trip_results=q('SELECT count(*) FROM cj_trip_scoped_result WHERE scope=%s', trip),
            fence_actions=q("SELECT md5(coalesce(string_agg(t::text,',' ORDER BY t::text),'')) FROM "
                            "cj_memory_erasure_fence t WHERE scope_digest=%s AND kind='action'", owner))
    return value


class Calls:
    """Counts hook executions per (operation label, target) and injects one failure where asked."""

    def __init__(self):
        self.executed, self.faults = [], {}

    @contextmanager
    def watching(self):
        calls = self
        originals = {cls: cls.execute for cls in (memory_payloads.PayloadHook, item_cleanup._ItemHook, MetadataHook)}

        def wrap(original):
            def execute(hook, request):
                key = (tool.label(request.operation_id), request.target)
                calls.executed.append(key)
                fault = calls.faults.pop(('execute',) + key, None)
                if fault is not None:
                    raise fault
                return original(hook, request)
            return execute
        run_original = memory_payloads.PayloadHook._run

        def run_then_fail(hook, cursor, request, *args):
            run_original(hook, cursor, request, *args)
            fault = calls.faults.pop(('after_run_updates', tool.label(request.operation_id)), None)
            if fault is not None:
                raise fault   # inside the hook's transaction, after its UPDATEs: everything rolls back
        receipt_original = Store.receipt

        def receipt(store, request, result):
            fault = calls.faults.pop(('receipt', tool.label(request.operation_id), request.target), None)
            if fault is not None:
                raise fault   # the hook transaction (deletion + result row) has committed; the receipt is lost
            return receipt_original(store, request, result)
        drive_original = tool.drive

        def drive(store, hooks, coordinator, op, target, actions):
            fault = calls.faults.pop(('before', op.label, target), None)
            if fault is not None:
                raise fault
            return drive_original(store, hooks, coordinator, op, target, actions)
        with patch.object(memory_payloads.PayloadHook, 'execute', wrap(originals[memory_payloads.PayloadHook])), \
                patch.object(item_cleanup._ItemHook, 'execute', wrap(originals[item_cleanup._ItemHook])), \
                patch.object(MetadataHook, 'execute', wrap(originals[MetadataHook])), \
                patch.object(memory_payloads.PayloadHook, '_run', run_then_fail), \
                patch.object(Store, 'receipt', receipt), patch.object(tool, 'drive', drive):
            yield self


def steps(w, subject, operation_id):
    with psycopg.connect(**w.config) as conn:
        states = dict(conn.execute('SELECT target,state FROM cj_cleanup_step WHERE subject_digest=%s AND '
                                   'operation_id=%s', (subject, operation_id)).fetchall())
        results = {r[0] for r in conn.execute(
            'SELECT s.target FROM cj_cleanup_step s JOIN cj_cleanup_domain_result r USING '
            '(subject_digest,operation_id,invocation_id) WHERE s.subject_digest=%s AND s.operation_id=%s',
            (subject, operation_id)).fetchall()}
    return states, results


def parity(w, op_row):
    """The dry run's unlocked predicates refuse exactly where require_intent refuses (superuser, rolled back)."""
    subject, operation_id, plan_raw = op_row[0], op_row[1], bytes(op_row[2])
    plan = json.loads(plan_raw)
    selection = Selection.from_dict(plan['business/message']['selection'])
    store = Store(lambda: None, subject, lambda stage: None)
    request = Coordinator(store, lambda: w.s21, {}).request(operation_id, 'business/message',
                                                           plan['business/message']['domain_scope'], selection)

    def both(tamper):
        with psycopg.connect(**w.config) as conn, conn.cursor() as cur:
            cur.execute(tamper[0], tamper[1]) if tamper else None
            verdicts = []
            for check in (require_intent, tool.check_intent):
                cur.execute('SAVEPOINT p')
                try:
                    check(cur, request)
                    verdicts.append('pass')
                except Exception:   # Denied/Conflict of the image, Refused of the tool
                    verdicts.append('refuse')
                cur.execute('ROLLBACK TO SAVEPOINT p')
            conn.rollback()
        return verdicts
    assert both(None) == ['pass', 'pass']
    assert both(("UPDATE cj_cleanup_step SET request_digest=%s WHERE operation_id=%s AND target='business/message'",
                 ('0' * 64, operation_id))) == ['refuse', 'refuse']
    # (the plan itself is immutable by trigger: blocked is the plan-level predicate that can change)
    assert both(('UPDATE cj_cleanup_operation SET blocked=true WHERE operation_id=%s', (operation_id,))) == [
        'refuse', 'refuse']
    assert both(("UPDATE cj_cleanup_step SET state='unknown' WHERE operation_id=%s AND target='business/message'",
                 (operation_id,))) == ['refuse', 'refuse']


def assert_counted(entries, planned):
    """#3084: an operation whose 8 targets ran in one execution prints per table what the dry run counted, and any one
    table's count changed makes counts_match_dry_run false."""
    assert entries
    for label, entry in entries.items():
        assert entry['counts_match_dry_run'] is True, (label, entry, planned[label])
        tables = 0
        for target in ORDER:
            expected = tool.comparable(target, planned[label].get(target))
            assert tool.comparable(target, entry['counts'].get(target)) == expected, (label, target)
            for path in expected:
                changed = json.loads(json.dumps(planned[label]))
                node = changed[target]
                for part in path[:-1]:
                    node = node[part]
                node[path[-1]] += 1
                assert tool.counts_match(changed, entry['counts'], entry['actions']) is False, (label, target, path)
                tables += 1
        assert tables >= 5, (label, tables)
        assert entry['counts']['business/memory-authoritative']['cj_memory_item'] == 1
        assert entry['counts']['business/cleanup-metadata']['step_request_bytes'] == len(ORDER)
        # comparable() omits zero rows. Require both keys even for a zero-span item.
        actual = entry['counts']['business/memory-authoritative']
        expected = planned[label]['business/memory-authoritative']
        assert actual['cj_memory_item_span'] == expected['cj_memory_item_span']
        assert actual['cj_memory_deletion_record:complete'] == expected['cj_memory_deletion_record:complete'] == 1


def assert_authority_changes(before, now, authority):
    """Compare the prediction to committed changes, including operations resumed across runs."""
    assert now['spans'] == 1
    assert before['spans'] - now['spans'] == authority['cj_memory_item_span']
    assert before['deletion_records'] == now['deletion_records'] == 1
    assert before['completed'] == 0
    assert now['completed'] == authority['cj_memory_deletion_record:complete'] == 1


def exercise(root, path):
    w = build(root, path)
    with TestClient(erasure_app(w, w.s21_path)) as client:
        for who in ACTORS:
            stuck(w, client, who, 'diet.spicy', 'delete-' + who)
    rows = operations(w)
    assert len(rows) == 5 and all(sha256(bytes(r[3])).hexdigest() == tool.S21_REGISTRY_SHA256 and r[4] is False
                                  for r in rows)
    before_ops = {(r[0], r[1]): (sha256(bytes(r[3])).hexdigest(), r[4]) for r in rows}
    for subject, operation_id, *_ in rows:
        states, results = steps(w, subject, operation_id)
        assert states == {'business/message': 'in_progress'} and results == set(), states
    whitelist = sorted(tool.digest_of(r[1]) for r in rows)
    by_label = {tool.label(r[1]): r for r in rows}
    scopes = {tool.label(r[1]): json.loads(bytes(r[2]))['business/message']['domain_scope'] for r in rows}
    fence = {label: scope_state(w, scope)['fence_actions'] for label, scope in scopes.items()}

    # The premise of plan section 1: under S22 the App's GET and POST change nothing and never block.
    snapshot = digest(w.config)
    with TestClient(erasure_app(w, w.current_path)) as client:
        for who in ACTORS:
            response = client.post('/v1/memory-erasures', content=action(w, who, 'diet.spicy', 'delete-' + who),
                                   headers=w.headers[who])
            assert response.status_code == 503, response.text
            progress = ok(client.get('/v1/memory-erasure-progress', params={'action_id': 'delete-' + who},
                                     headers=w.headers[who]))['result']
            assert progress['online_status'] == 'in_progress', progress
    assert digest(w.config) == snapshot
    print('PASS S22 App POST of the same action 503 and GET in_progress: no row changes, nothing blocked')

    parity(w, rows[0])
    print('PASS dry-run unlocked predicates refuse what require_intent refuses (request digest, blocked, unknown)')

    # Dry runs: read only, also on connections that cannot write.
    snapshot = digest(w.config)
    code, dry = recover(w, dict(mode='dry-run', whitelist=None))
    assert code == 0 and dry['result'] == tool.RESULT_DRYRUN and dry['conclusion'] == 'READY', dry
    code, checked = recover(w, dict(mode='dry-run', whitelist=whitelist), runtime_type=ReadOnlyRuntime)
    assert code == 0 and checked['conclusion'] == 'READY' and checked['whitelist_relation'] == 'ok', checked
    assert digest(w.config) == snapshot
    g = checked['global_counts']
    assert (g['blocked'], g['blocked_outside'], g['in_progress_outside'], g['unknown_outside'], g['chosen']) == (
        0, 0, 0, 0, 5), g
    assert checked['candidates'] == 5 and checked['first_run'] is True
    assert checked['registry_groups'] == {tool.S21_REGISTRY_SHA256[:16]: 5}
    for entry in checked['operations']:
        assert entry['refusals'] == [] and entry['equals_s21'] and not entry['equals_current'], entry
        assert entry['allowed_difference'] and entry['difference'] == {
            'business/message': ['objects', 'sensitive_fields'],
            'business/trip-authoritative': ['objects', 'sensitive_fields'],
            'checkpoints/run': ['retention_details', 'sensitive_fields']}
        assert entry['message_results'] == 0 and entry['read_plan'] == 'ok' and entry['item'] == 'withdrawn'
        assert entry['counts']['business/memory-authoritative']['cj_memory_item'] == 1
        assert entry['counts']['business/memory-authoritative']['cj_memory_erasure_manifest'] == 1
    text = json.dumps(checked)
    for r in rows:
        for secret in (r[0], r[1], scopes[tool.label(r[1])]):
            assert secret not in text
    for who in ACTORS:
        assert who not in text and w.items[who, 'diet.spicy'][0] not in text
    planned = {e['label']: e['counts'] for e in checked['operations']}
    states_before = {label: scope_state(w, scope) for label, scope in scopes.items()}
    print('PASS dry run READ ONLY (also default_transaction_read_only=on): 5 candidates, S21 text with the reviewed '
          'difference, 0 results, read_plan ok, global outside counts 0, no identifier printed')

    # Whole refusals, nothing changes.
    refused(w, execute(whitelist[:4]), 'whitelist_size')
    refused(w, execute(whitelist + ['f' * 64]), 'whitelist_size')
    refused(w, execute(whitelist[:4] + ['f' * 64]), 'candidates_outside_whitelist')
    refused(w, execute(whitelist[:4] + whitelist[:1]), 'whitelist_duplicate')
    refused(w, dict(mode='execute', whitelist=None), 'whitelist_required')
    print('PASS whitelist one short, one extra, one replaced, a duplicate, none: refused, every key table unchanged')
    refused(w, execute(whitelist, image=None), 'image_required')
    refused(w, execute(whitelist, image='sha256:' + 'd' * 64), 'image_mismatch')
    refused(w, dict(mode='dry-run', whitelist=whitelist, image='sha256:' + 'd' * 64), 'image_mismatch')
    print('PASS execute without --image, or with another image id (also a dry run): refused, every key table unchanged')

    document = tool._document(w.current_path.read_bytes())
    leaves = tool._leaves(document)
    leaves['business/usage']['retention'] = 'an unreviewed change'
    extra = freeze_controls(encode(document), w.inventory, versions=VERSIONS)
    s21_document = tool._document(w.s21_path.read_bytes())
    tool._leaves(s21_document)['checkpoints/run']['sensitive_fields'] = \
        tool._leaves(tool._document(w.current_path.read_bytes()))['checkpoints/run']['sensitive_fields']
    fewer = freeze_controls(encode(s21_document), w.inventory, versions=VERSIONS)
    document = tool._document(w.current_path.read_bytes())
    tool._leaves(document)['checkpoints/run']['cleanup_hook'] = 'changed'
    other_key = freeze_controls(encode(document), w.inventory, versions=VERSIONS)
    for current in (extra, fewer, other_key):
        refused(w, execute(whitelist), 'registry_difference_not_reviewed', current=current)
    print('PASS current registry with one difference more, one less, or another checkpoints/run key: refused, unchanged')

    # The payload barrier held by someone else: exit 3, nothing written.
    snapshot = digest(w.config)
    with psycopg.connect(**w.config, autocommit=True) as holder:
        for scope in scopes.values():
            assert holder.execute('SELECT pg_try_advisory_lock(cj_payload_barrier_key(%s))', (scope,)).fetchone()[0]
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['done']) == (3, tool.RESULT_BUSY, []), value
    assert digest(w.config) == snapshot
    print('PASS payload barrier not ready: exit 3, every key table unchanged')

    first = sorted(whitelist)[0][:16]
    subject, operation_id = by_label[first][0], by_label[first][1]
    calls = Calls()
    # (c) the checkpoints/run hook fails after its UPDATEs: one transaction, rolled back, no result row.
    calls.faults[('after_run_updates', first)] = RuntimeError('injected')
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['label'], value['error']) == (1, tool.RESULT_FAILED, first, 'RuntimeError'), value
    states, results = steps(w, subject, operation_id)
    assert states == {'business/message': 'confirmed', 'checkpoints/run': 'in_progress'}, states
    assert results == {'business/message'}
    after_c = scope_state(w, scopes[first])
    for key in ('cj_run_record.usage_input_bytes', 'cj_run_step_usage.input_bytes',
                'cj_run_metered_operation.input_bytes', 'jobs'):
        assert after_c[key] == states_before[first][key], key   # no result row = nothing of it committed
    assert calls.executed == [(first, 'business/message'), (first, 'checkpoints/run')]
    print('PASS (c) checkpoints/run hook failed after its UPDATEs: in_progress, no result row, inputs intact')

    # (b) rerun: the protocol exception executes checkpoints/run; its receipt is then lost.
    calls.executed.clear()
    calls.faults[('receipt', first, 'checkpoints/run')] = RuntimeError('injected')
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['label']) == (1, tool.RESULT_FAILED, first), value
    states, results = steps(w, subject, operation_id)
    assert states['checkpoints/run'] == 'in_progress' and 'checkpoints/run' in results
    after_b = scope_state(w, scopes[first])
    copies = lambda state: sum(state[t + '.' + c] for t, c in INPUTS)  # noqa: E731
    assert copies(after_b) < copies(states_before[first])   # the re-executed hook did erase
    assert calls.executed == [(first, 'checkpoints/run')]

    # (i) rerun: reconcile (no second execute, nothing more deleted), then stop before metadata (pending).
    calls.executed.clear()
    calls.faults[('before', first, 'business/cleanup-metadata')] = RuntimeError('injected')
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['label']) == (1, tool.RESULT_FAILED, first), value
    assert (first, 'checkpoints/run') not in calls.executed
    after_i = scope_state(w, scopes[first])
    for key in ('cj_run_record.usage_input_bytes', 'cj_run_step_usage.input_bytes',
                'cj_run_metered_operation.input_bytes', 'jobs', 'proofs', 'proofs_run'):
        assert after_i[key] == after_b[key], key
    states, results = steps(w, subject, operation_id)
    assert states.get('business/memory-authoritative') == 'confirmed' and 'business/cleanup-metadata' not in states
    assert after_i['manifests'] == 0 and after_i['items'] == states_before[first]['items'] - 1
    print('PASS (b) receipt lost after the hook committed: rerun reconciled, hook not run again, nothing more deleted')

    # (i) again, now inside the metadata hook: intent committed, no result.
    calls.executed.clear()
    calls.faults[('execute', first, 'business/cleanup-metadata')] = RuntimeError('injected')
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['label']) == (1, tool.RESULT_FAILED, first), value
    states, results = steps(w, subject, operation_id)
    assert states['business/cleanup-metadata'] == 'in_progress' and 'business/cleanup-metadata' not in results

    # (i), then blocker 1 of review #3042 for authority: the next operation's authority hook commits (manifest and
    # item deleted, result row written) and its receipt is lost.
    second, third = (d[:16] for d in sorted(whitelist)[1:3])
    calls.executed.clear()
    calls.faults[('receipt', second, 'business/memory-authoritative')] = RuntimeError('injected')
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['label']) == (1, tool.RESULT_FAILED, second), value
    assert [d['label'] for d in value['done']] == [first]
    assert value['done'][0]['actions']['business/cleanup-metadata'] == 'reexecute'
    print('PASS (i) authority confirmed, metadata pending and then in_progress without result: reruns finished it')
    assert (second, 'business/memory-authoritative') in calls.executed
    states, results = steps(w, by_label[second][0], by_label[second][1])
    assert states['business/memory-authoritative'] == 'in_progress' and 'business/memory-authoritative' in results
    assert 'business/cleanup-metadata' not in states
    after_authority = scope_state(w, scopes[second])
    assert after_authority['manifests'] == 0 and after_authority['items'] == states_before[second]['items'] - 1

    # Rerun: the authority step reconciles (its hook is not run again, nothing more deleted); then the metadata hook
    # of the third operation commits (plan and request bytes erased, result written) and its receipt is lost.
    calls.executed.clear()
    calls.faults[('receipt', third, 'business/cleanup-metadata')] = RuntimeError('injected')
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result'], value['label']) == (1, tool.RESULT_FAILED, third), value
    done = {d['label']: d for d in value['done']}
    assert done[second]['actions']['business/memory-authoritative'] == 'reconcile'
    assert done[second]['actions']['business/cleanup-metadata'] == 'advance'
    assert (second, 'business/memory-authoritative') not in calls.executed
    assert scope_state(w, scopes[second]) == after_authority
    assert steps(w, by_label[second][0], by_label[second][1]) == ({t: 'confirmed' for t in ORDER}, set(ORDER))
    print('PASS (#3042) authority hook committed, receipt lost: rerun reconciled it, hook not run again, '
          'nothing more deleted, operation complete')
    assert (third, 'business/cleanup-metadata') in calls.executed
    states, results = steps(w, by_label[third][0], by_label[third][1])
    assert states['business/cleanup-metadata'] == 'in_progress' and results == set(ORDER), (states, results)
    assert next(bytes(r[2]) if r[2] is not None else None for r in operations(w) if r[1] == by_label[third][1]) is None
    after_metadata = scope_state(w, scopes[third])

    # The dry run sees it as recoverable (read only), then the run finishes it with the image's Store.recover.
    snapshot = digest(w.config)
    code, dry = recover(w, dict(mode='dry-run', whitelist=whitelist, image=IMAGE), runtime_type=ReadOnlyRuntime)
    assert digest(w.config) == snapshot
    assert code == 0 and dry['conclusion'] == 'READY' and dry['image_checked'] is True, dry
    entry = next(e for e in dry['operations'] if e['label'] == third)
    assert entry['metadata_recover'] is True and entry['refusals'] == [] and entry['read_plan'] == 'not_needed'
    calls.executed.clear()
    with calls.watching():
        code, value = recover(w, execute(whitelist))
    assert (code, value['result']) == (0, tool.RESULT_DONE), value
    done = {d['label']: d for d in value['operations']}
    assert done[first]['status'] == done[second]['status'] == 'complete'
    assert done[first]['actions'] == done[second]['actions'] == {}
    assert done[third]['actions'] == {'business/cleanup-metadata': 'recover'}
    assert not any(label == third for label, _ in calls.executed)
    assert scope_state(w, scopes[third]) == after_metadata
    assert steps(w, by_label[third][0], by_label[third][1]) == ({t: 'confirmed' for t in ORDER}, set(ORDER))
    print('PASS (#3042) metadata hook committed, receipt lost: dry run READY (metadata_recover), Store.recover wrote '
          'confirmed, hook not run again, nothing more deleted')
    for label in done:
        if label not in (first, second, third):
            assert done[label]['actions']['business/message'] == 'reexecute'
            assert all(done[label]['actions'][t] == 'advance' for t in ORDER[1:]), done[label]
    assert_counted({label: done[label] for label in done if label not in (first, second, third)}, planned)
    assert done[first]['counts'] == {} and done[first]['counts_match_dry_run'] is None
    assert done[third]['counts'] == {} and done[third]['counts_match_dry_run'] is None

    # (a) everything finished as the traveller confirmed; nothing else changed.
    rows_after = operations(w)
    assert {(r[0], r[1]): (sha256(bytes(r[3])).hexdigest(), r[4]) for r in rows_after} == before_ops
    for subject_, operation_id_, plan, *_ in rows_after:
        assert plan is None
        states, results = steps(w, subject_, operation_id_)
        assert states == {t: 'confirmed' for t in ORDER} and results == set(ORDER), states
    for label, scope in scopes.items():
        now = scope_state(w, scope)
        before = states_before[label]
        count = planned[label]
        assert now['fence_actions'] == fence[label]
        assert now['manifests'] == 0 and now['items'] == before['items'] - 1
        authority = count['business/memory-authoritative']
        assert_authority_changes(before, now, authority)
        assert before['sources'] - now['sources'] == authority['cj_memory_source']
        assert before['operations'] - now['operations'] == authority['cj_memory_operation']
        derived = count['memory-derived']
        assert before['origins'] - now['origins'] == derived['cj_memory_history_origin']
        assert before['history_jobs'] - now['history_jobs'] == derived['cj_memory_history_job']
        assert before['candidate_actions'] - now['candidate_actions'] == derived['cj_memory_history_candidate_action']
        assert before['management'] - now['management'] == count['business/memory-management-actions'][
            'cj_memory_management_action']
        assert before['trip_results'] - now['trip_results'] == count['business/trip-authoritative'][
            'cj_trip_scoped_result']
        inputs = count['checkpoints/run']['inputs']
        for table, column in INPUTS:
            assert before[table + '.' + column] - now[table + '.' + column] == inputs.get(table + ':erase', 0), label
            assert inputs.get(table + ':verify_erased', 0) == 0
        assert sum(inputs.values()) > 0, label   # every account's answer RUN consumed the deleted item
        assert before['jobs'] - now['jobs'] == count['checkpoints/run']['jobs'].get('erase', 0)
        assert now['proofs_run'] - before['proofs_run'] == count['business/message']['runs_stopped']
    alice_jobs = planned[next(l for l, s in scopes.items() if s == scope_for(ISSUER, ACTORS[0]))]['checkpoints/run']
    assert alice_jobs['jobs'].get('erase', 0) >= 1
    code, after = recover(w, dict(mode='dry-run', whitelist=whitelist))
    assert code == 0 and after['candidates'] == 0 and after['global_counts']['in_progress_outside'] == 0
    assert all(e['complete'] for e in after['operations'])
    print('PASS (a) 5 S21 erasures finished on the S22 registry: 8 steps confirmed each, item/sources/manifest and '
          'related inputs gone, counts equal the dry run, registry_bytes/blocked/fence action rows unchanged')

    # (h) another stuck memory erasure outside the whitelist: counted outside, never touched.
    with TestClient(erasure_app(w, w.s21_path)) as client:
        stuck(w, client, ACTORS[3], 'mobility.fact', 'delete-other-' + ACTORS[3])
    other = next(r for r in operations(w) if tool.digest_of(r[1]) not in whitelist)
    code, value = recover(w, dict(mode='dry-run', whitelist=whitelist))
    assert code == 0 and value['conclusion'] == 'NOT_READY', value
    assert value['whitelist_relation'] == 'candidates_outside_whitelist'
    assert value['global_counts']['in_progress_outside'] == 1
    assert [e['whitelisted'] for e in value['operations'] if e['candidate']] == [False]
    refused(w, execute(whitelist), 'candidates_outside_whitelist')
    assert steps(w, other[0], other[1]) == ({'business/message': 'in_progress'}, set())
    print('PASS (h) another in_progress memory erasure outside the whitelist: counted outside, execute refused, untouched')

    # (f) blocked: the S22 audit (Coordinator.query) latches it. Whitelisted, it refuses the whole run.
    Store(Runtime(w.database, configuration(w, w.current_path), scope_for).connect, other[0],
          lambda stage: None).audit(other[1], w.current)
    mixed = sorted(whitelist[:4] + [tool.digest_of(other[1])])
    refused(w, execute(mixed), 'operation_blocked')
    # unknown: an S21-style App retry reconciled the in_progress intent (no result -> unknown).
    with TestClient(erasure_app(w, w.s21_path)) as client:
        stuck(w, client, ACTORS[4], 'mobility.fact', 'delete-unknown-' + ACTORS[4])
    unknown = next(r for r in operations(w) if tool.digest_of(r[1]) not in whitelist and r[1] != other[1])
    plan = json.loads(bytes(unknown[2]))
    runtime = Runtime(w.database, configuration(w, w.s21_path), scope_for)
    store = runtime.store(unknown[0])
    scope = plan['business/message']['domain_scope']
    coordinator = Coordinator(store, runtime.registry, payload_hooks(store, scope, AssociationReader(store, scope)))
    coordinator.reconcile(coordinator.request(unknown[1], 'business/message', scope,
                                              Selection.from_dict(plan['business/message']['selection'])))
    assert steps(w, unknown[0], unknown[1])[0] == {'business/message': 'unknown'}
    mixed = sorted(whitelist[:3] + [tool.digest_of(other[1]), tool.digest_of(unknown[1])])
    value = refused(w, execute(mixed), 'step_unknown')
    assert 'operation_blocked' in value['reason']
    print('PASS (f) a whitelisted erasure blocked or with an unknown step: refused, every key table unchanged')


if __name__ == '__main__':
    with patch.dict(os.environ, {'CJ_ENV': 'local'}), tempfile.TemporaryDirectory(prefix='erasure-recover-') as folder:
        exercise(Path(folder), Path(os.environ['CJ_E2E_CONNINFO']))
    print('PASS #3029 memory erasure recovery tool on restricted PG')
