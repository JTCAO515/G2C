"""#3051. Local signed account operations on the private cleanup_complete_stable cluster."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from fastapi.testclient import TestClient
import psycopg
import pytest

from cj_api.local_app import LocalDatabase, create_local_app, scope_for
from cj_api.local_cleanup import Configuration, Runtime
from cj_api.local_worker_context import checker_for
from cj_cleanup.coordinator import Coordinator
from cj_cleanup.core import Denied, digest, encode
from cj_cleanup.device_bridge import DeviceHook
from cj_cleanup.gateway_store import GatewayStore
from cj_cleanup.metadata_hook import MetadataHook
from cj_cleanup.postgres import Unavailable
from cj_cleanup.store import CODECS, Store

import dev_auth


DEVICE = 'device-cache/sdk-session-keychain'
FEEDBACK = 'business/feedback-private-actions'
METADATA = 'business/cleanup-metadata'
INVENTORY = (FEEDBACK, DEVICE, METADATA)


def exercise_pin(root, path):
    auth = root / 'pin-auth'
    subjects = ['pin-race', 'pin-unsafe', 'pin-off', 'pin-new', 'pin-toggle', 'pin-removed']
    races = ['pin-intent', 'pin-confirm', 'pin-fence', 'pin-root', 'pin-plan', 'pin-target']
    dev_auth.init(auth, subjects + races)
    config = json.loads(path.read_bytes())
    catalog = json.loads((Path(__file__).resolve().parents[2] / 'storage-registry.json').read_bytes())
    controls = next(s for s in catalog['stores'] if s['id'] == 'cleanup-control')
    registry = root / 'pin-registry.json'
    document = dict(version='pin-original', stores=[
        dict(id='device-cache', objects=[dict(id='sdk-session-keychain', cleanup_protocol='CLEANUP@1.1')]),
        dict(id='business', objects=[dict(id=k.split('/')[1], cleanup_protocol='CLEANUP@1.1')
                                     for k in (FEEDBACK, METADATA)]), controls])
    original = encode(document)
    document['stores'][0]['objects'][0]['sensitive_fields'] = 'revised'
    described = encode(document)
    document['version'] = 'third'
    third = encode(document)
    document['stores'][0]['objects'][0]['principal_binding'] = 'different'
    unsafe = encode(document)
    added = encode(dict(document, stores=[*json.loads(third)['stores'], dict(id='new-target')]))
    removed = encode(dict(document, stores=document['stores'][1:]))
    options = Configuration({'pin': b'synthetic-private-pin-test-only-1'}, 'pin', 3600, INVENTORY, registry,
                            control_records=True, pin_descriptive_drift='on')
    runtime = Runtime(LocalDatabase(path), options, scope_for)
    gateway = runtime.host_gateway(checker_for(auth))
    off = Runtime(LocalDatabase(path), replace(options, pin_descriptive_drift='off'), scope_for).host_gateway(checker_for(auth))
    with pytest.raises(ValueError):
        Runtime(LocalDatabase(path), replace(options, pin_descriptive_drift='yes'), scope_for).host_gateway(checker_for(auth))

    def exercise(who, drift):
        registry.write_bytes(original)
        token = dev_auth.token(auth, who, 30)

        def post(url, value, scheme='Bearer', credential=token, status=200):
            response = client.post(url, content=encode(value),
                                   headers={'Authorization': scheme + ' ' + credential, 'Content-Type': 'application/octet-stream'})
            assert response.status_code == status, (response.status_code, response.text)
            return response.json()

        device = post('/v4/cleanup-devices', dict(version='CLEANUP-DEVICE@4', action_id='register',
                      device_id='device-' + who, state_ref=digest(who.encode())))
        binding = device['binding_id']
        subject = device['scope_digest']
        prepared = post('/v1/account-cleanup-operations', dict(version='CLEANUP-API@1', action_id='prepare', binding_id=binding))
        op = prepared['operation_id']
        url = '/v1/account-cleanup-operations/' + op
        confirm = dict(version='CLEANUP-API@1', registry_digest=prepared['registry_digest'], confirmation='DELETE_ACCOUNT')
        registry.write_bytes(described)
        post(url + '/confirmation', confirm, status=409)
        metadata = GatewayStore(runtime.store(subject))
        assert metadata.active_operation() is None and metadata.query(op).phase == 'prepared'
        with pytest.raises(Denied):
            gateway.resume(subject, op)
        registry.write_bytes(original)
        frozen = runtime.registry()
        if who in ('pin-confirm', 'pin-fence', 'pin-root', 'pin-plan'):
            # Force drift after initial validation, or corrupt the operation
            # binding after creation but before the retirement transaction.
            owner, method = (Coordinator, 'create') if who == 'pin-confirm' else (GatewayStore, 'confirm')
            original_method = Coordinator.create if who == 'pin-confirm' else GatewayStore.confirm

            def interleave(instance, *args, **kwargs):
                if who in ('pin-confirm', 'pin-fence'):
                    registry.write_bytes(described)
                else:
                    with psycopg.connect(**config) as audit:
                        if who == 'pin-root':
                            audit.execute('UPDATE cj_cleanup_operation SET inventory=%s::jsonb WHERE operation_id=%s',
                                          (json.dumps([FEEDBACK]), op))
                        else:
                            audit.execute('UPDATE cj_cleanup_request SET plan_bytes=%s,plan_digest=%s WHERE operation_id=%s',
                                          (modified, digest(modified), op))
                return original_method(instance, *args, **kwargs)

            modified_plan = json.loads(metadata.query(op).plan_bytes)
            modified_plan[METADATA]['domain_scope'] = 'different'
            modified = encode(modified_plan)
            with patch.object(owner, method, interleave):
                post(url + '/confirmation', confirm, status=409)
            assert metadata.active_operation() is None and metadata.query(op).phase == 'prepared'
            with psycopg.connect(**config) as audit:
                assert audit.execute('SELECT count(*) FROM cj_cleanup_step WHERE operation_id=%s', (op,)).fetchone() == (0,)
            for raw in (described, original):
                registry.write_bytes(raw)
                progress_read = client.get(url, headers={'Authorization': 'Cleanup ' + prepared['progress_token']})
                assert progress_read.status_code == 200 and progress_read.json()['status'] == 'awaiting_confirmation'
            assert post('/v1/account-cleanup-operations', dict(version='CLEANUP-API@1', action_id='next',
                        binding_id=binding))['phase'] == 'prepared'
            print('PASS #3117 confirmation conflict, no retirement, no steps, progress readable:', who)
            return
        result = post(url + '/confirmation', confirm)
        assert result['online_status'] == 'unknown' and metadata.active_operation() == op
        assert result['business_access'] == 'revoked'
        captured = metadata.query(op)
        plan = json.loads(captured.plan_bytes)
        coordinator = Coordinator(metadata.store, lambda: frozen, {})
        expected = {}
        for entry in frozen.entries:
            selection = plan[entry.registry_id]
            request = coordinator.request(op, entry.registry_id, selection['domain_scope'],
                                          CODECS[entry.protocol].Selection.from_dict(selection['selection']))
            expected[entry.registry_id] = request.digest

        def state():
            with psycopg.connect(**config) as audit:
                row = audit.execute('SELECT blocked,registry_bytes,targets,xmin::text FROM cj_cleanup_operation '
                                    'WHERE operation_id=%s', (op,)).fetchone()
                assert bytes(row[1]) == original and sorted(row[2]) == sorted(INVENTORY)
                steps = audit.execute('SELECT target,request_digest,state FROM cj_cleanup_step WHERE operation_id=%s '
                                      'ORDER BY target', (op,)).fetchall()
                return row[0], row[3], steps, metadata.query(op).revision

        def progress():
            response = client.get(url, headers={'Authorization': 'Cleanup ' + prepared['progress_token']})
            assert response.status_code == 200
            return response.json()['online_status']

        call = post('/v4/cleanup-device-calls', dict(version='CLEANUP-DEVICE@4', action_id='call',
                    binding_id=binding, reason='session_invalid'), 'Device', device['device_token'])['invocation']
        invocation = call['call']['invocation_id']
        receipt = dict(version='CLEANUP-DEVICE@4', action_id='report', operation_id=op, invocation_id=invocation,
                       binding_id=binding, request_digest=call['request_digest'], outcome='confirmed')

        def proof():
            response = client.get('/v2/cleanup-device-completions/' + invocation,
                                  params={'request_digest': call['request_digest']},
                                  headers={'Authorization': 'Device ' + device['device_token']})
            assert response.status_code == 200
            value = response.json()
            assert value['registry_digest'] == digest(original) and value['business_access'] == 'not_granted'
            return value['content_status']

        before = state()
        assert before[0] is False and (DEVICE, expected[DEVICE], 'unknown') in before[2]
        registry.write_bytes(described)
        assert progress() == proof() == 'unknown' and state() == before
        if who in ('pin-intent', 'pin-target'):
            changed = json.loads(original)
            leaf = changed['stores'][1]['objects'][1]
            leaf['retention'] = 'description only'
            registry.write_bytes(encode(changed))
            intent, execute = Store.intent, MetadataHook.execute
            committed, executions = [], []

            def change_after_commit(store, request):
                created = intent(store, request)
                if created and request.target == METADATA:
                    committed.append(request.digest)
                    if who == 'pin-intent':
                        leaf['principal_binding'] = 'different'
                    else:
                        leaf['objects'] = ['different-table']
                    registry.write_bytes(encode(changed))
                return created

            def track(hook, request):
                executions.append(request.digest)
                return execute(hook, request)

            with patch.object(Store, 'intent', change_after_commit), patch.object(MetadataHook, 'execute', track):
                post('/v4/cleanup-device-receipts', receipt, 'Cleanup', call['receipt_token'], 403)
            assert committed == [expected[METADATA]] and executions == []
            assert metadata.query(op).plan_bytes == captured.plan_bytes and metadata.active_operation() == op
            blocked, _, steps, _ = state()
            assert blocked and (METADATA, expected[METADATA], 'in_progress') in steps
            with psycopg.connect(**config) as audit:
                assert audit.execute('SELECT plan_bytes FROM cj_cleanup_operation WHERE operation_id=%s',
                                     (op,)).fetchone()[0] == captured.plan_bytes
                assert audit.execute('SELECT count(*) FROM cj_cleanup_domain_result WHERE operation_id=%s AND request_digest=%s',
                                     (op, expected[METADATA])).fetchone() == (0,)
            registry.write_bytes(original)
            assert progress() == proof() == 'blocked'
            with pytest.raises(Denied):
                gateway.resume(subject, op)
            print('PASS #3117 drift after final intent commit, no execution, original plans and fence intact:', who)
            return
        if drift is not None:
            registry.write_bytes(drift)
            with patch.object(DeviceHook, 'reconcile', side_effect=AssertionError('unsafe reconcile')):
                if who == 'pin-off':
                    assert json.loads(off.progress(prepared['progress_token'], op, encode))['online_status'] == 'blocked'
                elif who == 'pin-toggle':
                    # A semantic change between request construction and the dispatch audit.
                    # Preflight, confirmed feedback, then device intent. Drift at dispatch.
                    reads = iter((frozen, frozen, frozen, runtime.registry()))
                    with patch.object(gateway, 'current_registry', side_effect=lambda: next(reads)):
                        with pytest.raises(Denied):
                            gateway.resume(subject, op)
                else:
                    with pytest.raises(Denied):
                        gateway.resume(subject, op)
            assert progress() == proof() == 'blocked' and state()[0] is True
            registry.write_bytes(original)
            assert progress() == proof() == 'blocked' and state()[2] == before[2]
            assert metadata.active_operation() == op
            return

        # A valid digest belonging to another confirmation cannot authorize pinning.
        with psycopg.connect(**config) as audit:
            audit.execute('UPDATE cj_cleanup_request SET confirmation_digest=%s WHERE operation_id=%s',
                          (digest(b'another-confirmation'), op))
        with pytest.raises(Denied):
            gateway.resume(subject, op)
        with pytest.raises(Denied):
            gateway.device_completion(device['device_token'], invocation, call['request_digest'], encode,
                                      device_version='CLEANUP-DEVICE@4', completion_version='CLEANUP-DEVICE-COMPLETION@2')
        with psycopg.connect(**config) as audit:
            audit.execute('UPDATE cj_cleanup_request SET confirmation_digest=%s WHERE operation_id=%s',
                          (captured.confirmation_digest, op))
        assert state() == before
        registry.write_bytes(third)
        assert gateway.resume(subject, op)['online_status'] == 'unknown'
        registry.write_bytes(original)
        assert progress() == 'unknown'
        registry.write_bytes(third)

        def submit():
            return post('/v4/cleanup-device-receipts', receipt, 'Cleanup', call['receipt_token'])['state']

        # The signed device receipt commits, the callback fails, original intent remains unknown.
        with patch.object(DeviceHook, 'reconcile', side_effect=Unavailable('injected')):
            post('/v4/cleanup-device-receipts', receipt, 'Cleanup', call['receipt_token'], 503)
        assert progress() == proof() == 'unknown'
        rendezvous = Barrier(2, timeout=15)
        reconcile, execute = DeviceHook.reconcile, MetadataHook.execute
        executions = []

        def together(hook, request):
            assert request.digest == expected[DEVICE]
            rendezvous.wait()
            return reconcile(hook, request)

        def count(hook, request):
            executions.append(request.digest)
            return execute(hook, request)

        with patch.object(DeviceHook, 'reconcile', together), patch.object(MetadataHook, 'execute', count):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = [pool.submit(submit) for _ in range(2)]
                assert [r.result(timeout=30) for r in results] == ['confirmed', 'confirmed']
        assert executions == [expected[METADATA]]
        assert progress() == proof() == 'complete'
        after = state()
        assert after[0] is False and after[2] == sorted((t, d, 'confirmed') for t, d in expected.items())
        assert submit() == 'confirmed' and state() == after
        assert metadata.active_operation() == op
        post('/v4/cleanup-device-receipts', dict(receipt, action_id='conflict'), 'Cleanup', call['receipt_token'], 409)

        def drift_during_projection(value):
            registry.write_bytes(described)
            return encode(value)

        with pytest.raises(Unavailable):
            gateway.device_completion(device['device_token'], invocation, call['request_digest'], drift_during_projection,
                                      device_version='CLEANUP-DEVICE@4', completion_version='CLEANUP-DEVICE-COMPLETION@2')
        with psycopg.connect(**config) as audit:
            audit.execute('UPDATE cj_cleanup_operation SET blocked=true WHERE operation_id=%s', (op,))
        latched = state()
        assert latched[0] is True
        for raw in (original, described, unsafe, added):
            registry.write_bytes(raw)
            assert progress() == 'complete'
            assert proof() == ('complete' if raw in (original, described) else 'blocked')
            assert state() == latched
        assert metadata.active_operation() == op

    # The account-only switch does not change unfinished memory audit semantics.
    registry.write_bytes(original)
    store = runtime.store(digest(b'unrelated-memory-account'))
    memory = Coordinator(store, runtime.registry, {FEEDBACK: object()})
    memory_plan = {FEEDBACK: {'domain_scope': 'owner', 'selection':
                   {'kind': 'memory', 'item_id': 'test', 'item_version': 1, 'scope_epoch': 1}}}
    assert memory.create('memory', digest(b'memory-confirmation'), 'memory', memory_plan)['status'] == 'in_progress'
    registry.write_bytes(described)
    assert memory.query('memory')['status'] == 'blocked'

    with TestClient(create_local_app(conninfo_path=path, auth_dir=auth, cleanup_configuration=options)) as client:
        for scenario in races:
            exercise(scenario, None)
        for who, change in zip(subjects, (None, unsafe, described, added, unsafe, removed), strict=True):
            exercise(who, change)
    print('PASS #3051 signed V4/V2: repeated descriptive drift, fault, concurrent original reports, one dispatch, '
          'exact digests, latched history, prepared/off/owner/target changes and pre-dispatch drift refuse')
