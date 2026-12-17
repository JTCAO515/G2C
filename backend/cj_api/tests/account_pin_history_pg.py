"""#3051/#3031. Device receipts, historical mislabels and concurrent resubmits, for V3/V1 and V4/V2.

Same private restricted PG as account_pin_pg. Component inventory only. The mislabel is written
by Store.audit itself with the #3056 completeness check removed, as the pre-#3056 image did.
"""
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
from cj_cleanup.core import Denied, digest, encode
from cj_cleanup.device_bridge import DeviceHook
from cj_cleanup.gateway_store import GatewayStore
from cj_cleanup.metadata_hook import MetadataHook

import dev_auth


DEVICE = 'device-cache/sdk-session-keychain'
FEEDBACK = 'business/feedback-private-actions'
METADATA = 'business/cleanup-metadata'
INVENTORY = (FEEDBACK, DEVICE, METADATA)
# (device journal version, completion read version). One shared switch, two readers.
READERS = ((3, 1), (4, 2))


def exercise_history(root, path):
    auth = root / 'history-auth'
    names = ['history-v{}-{}'.format(device, case) for device, _ in READERS
             for case in ('proof', 'live', 'stopped')]
    dev_auth.init(auth, names)
    config = json.loads(path.read_bytes())
    catalog = json.loads((Path(__file__).resolve().parents[2] / 'storage-registry.json').read_bytes())
    controls = next(s for s in catalog['stores'] if s['id'] == 'cleanup-control')
    registry = root / 'history-registry.json'
    document = dict(version='history-original', stores=[
        dict(id='device-cache', objects=[dict(id='sdk-session-keychain', cleanup_protocol='CLEANUP@1.1')]),
        dict(id='business', objects=[dict(id=k.split('/')[1], cleanup_protocol='CLEANUP@1.1')
                                     for k in (FEEDBACK, METADATA)]), controls])
    original = encode(document)

    def variant(change):
        value = json.loads(original)
        change(value)
        return encode(value)

    version_only = variant(lambda v: v.update(version='history-next-release'))
    described = variant(lambda v: v['stores'][0]['objects'][0].update(retention='revised description'))
    unsafe = variant(lambda v: v['stores'][0]['objects'][0].update(principal_binding='different'))
    added = variant(lambda v: v['stores'].append(dict(id='later-target')))

    options = Configuration({'history': b'synthetic-private-history-key-01'}, 'history', 3600, INVENTORY, registry,
                            control_records=True, pin_descriptive_drift='on')
    database = LocalDatabase(path)
    runtime = Runtime(database, options, scope_for)
    gateway = runtime.host_gateway(checker_for(auth))
    off = Runtime(database, replace(options, pin_descriptive_drift='off'), scope_for).host_gateway(checker_for(auth))

    with TestClient(create_local_app(conninfo_path=path, auth_dir=auth, cleanup_configuration=options)) as client:
        def confirmed(who, device_version):
            registry.write_bytes(original)
            token = dev_auth.token(auth, who, 30)
            prefix = '/v{}/cleanup-device'.format(device_version)
            protocol = 'CLEANUP-DEVICE@{}'.format(device_version)

            def post(url, value, scheme='Bearer', credential=token, status=200):
                response = client.post(url, content=encode(value), headers={
                    'Authorization': scheme + ' ' + credential, 'Content-Type': 'application/octet-stream'})
                assert response.status_code == status, (response.status_code, response.text)
                return response.json()

            device = post(prefix + 's', dict(version=protocol, action_id='register', device_id='device-' + who,
                                             state_ref=digest(who.encode())))
            prepared = post('/v1/account-cleanup-operations', dict(version='CLEANUP-API@1', action_id='prepare',
                                                                   binding_id=device['binding_id']))
            op = prepared['operation_id']
            url = '/v1/account-cleanup-operations/' + op
            confirmation = dict(version='CLEANUP-API@1', registry_digest=prepared['registry_digest'],
                                confirmation='DELETE_ACCOUNT')
            result = post(url + '/confirmation', confirmation)
            assert result['online_status'] == 'unknown' and result['business_access'] == 'revoked'
            call = post(prefix + '-calls', dict(version=protocol, action_id='call', binding_id=device['binding_id'],
                                                reason='session_invalid'), 'Device', device['device_token'])['invocation']
            invocation = call['call']['invocation_id']
            receipt = dict(version=protocol, action_id='report', operation_id=op, invocation_id=invocation,
                           binding_id=device['binding_id'], request_digest=call['request_digest'], outcome='confirmed')
            subject = device['scope_digest']

            def state():
                with psycopg.connect(**config) as audit:
                    row = audit.execute('SELECT blocked,registry_bytes FROM cj_cleanup_operation WHERE operation_id=%s',
                                        (op,)).fetchone()
                    assert bytes(row[1]) == original
                    steps = audit.execute('SELECT target,request_digest,state FROM cj_cleanup_step WHERE operation_id=%s '
                                          'ORDER BY target', (op,)).fetchall()
                    results = audit.execute('SELECT count(*) FROM cj_cleanup_domain_result WHERE operation_id=%s',
                                            (op,)).fetchone()[0]
                return row[0], steps, results

            def progress():
                response = client.get(url, headers={'Authorization': 'Cleanup ' + prepared['progress_token']})
                assert response.status_code == 200
                return response.json()['online_status']

            def proof(completion_version, status=200):
                response = client.get('/v{}/cleanup-device-completions/{}'.format(completion_version, invocation),
                                      params={'request_digest': call['request_digest']},
                                      headers={'Authorization': 'Device ' + device['device_token']})
                assert response.status_code == status, (response.status_code, response.text)
                if status != 200:
                    return None
                value = response.json()
                assert value['registry_digest'] == digest(original) and value['business_access'] == 'not_granted'
                assert value['complete_scope'] == 'frozen_online_domains_only'
                return value['content_status']

            def proof_off(completion_version):
                return json.loads(off.device_completion(
                    device['device_token'], invocation, call['request_digest'], encode, device_version=protocol,
                    completion_version='CLEANUP-DEVICE-COMPLETION@{}'.format(completion_version)))['content_status']

            def submit():
                return post(prefix + '-receipts', receipt, 'Cleanup', call['receipt_token'])['state']

            def resubmit_confirmation():
                return client.post(url + '/confirmation', content=encode(confirmation), headers={
                    'Authorization': 'Bearer ' + token, 'Content-Type': 'application/octet-stream'}).status_code

            return type('Case', (), dict(op=op, subject=subject, state=staticmethod(state), progress=staticmethod(progress),
                                         proof=staticmethod(proof), proof_off=staticmethod(proof_off),
                                         submit=staticmethod(submit), resubmit=staticmethod(resubmit_confirmation)))

        def both(function):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(function) for _ in range(2)]
                return [f.result(timeout=30) for f in futures]

        for device_version, reader in READERS:
            # 1. Device receipt under descriptive drift, then concurrent resubmits.
            case = confirmed('history-v{}-proof'.format(device_version), device_version)
            registry.write_bytes(described)
            assert case.progress() == 'unknown' and case.proof(reader) == 'unknown'
            rendezvous = Barrier(2, timeout=15)
            reconcile, execute = DeviceHook.reconcile, MetadataHook.execute
            executions = []

            def together(hook, request):
                rendezvous.wait()
                return reconcile(hook, request)

            def count(hook, request):
                executions.append(request.target)
                return execute(hook, request)

            with patch.object(DeviceHook, 'reconcile', side_effect=Denied('injected')):
                with pytest.raises(AssertionError):
                    case.submit()
            assert case.progress() == 'unknown' and case.proof(reader) == 'unknown'
            with patch.object(DeviceHook, 'reconcile', together), patch.object(MetadataHook, 'execute', count):
                assert both(case.submit) == ['confirmed', 'confirmed']
            assert executions == [METADATA]
            assert case.progress() == case.proof(reader) == 'complete'
            assert case.proof_off(reader) == 'blocked'
            finished = case.state()
            assert finished[0] is False and {s for _, _, s in finished[1]} == {'confirmed'} and finished[2] == len(INVENTORY)
            with patch.object(MetadataHook, 'execute', count):
                assert both(case.submit) == ['confirmed', 'confirmed']
                # The retired account cannot confirm again, on this registry or any other.
                assert set(both(case.resubmit)) <= {401, 403, 409}
                for resumed in both(lambda: gateway.resume(case.subject, case.op)):
                    assert resumed['online_status'] == 'complete'
            assert executions == [METADATA] and case.state() == finished
            print('PASS #3051 V{}/V{}: receipt under drift, concurrent reports, resubmits and resumes, one dispatch'.format(
                device_version, reader))

            # 2. Historical mislabel, written by the audit that shipped before #3056.
            registry.write_bytes(unsafe)
            store = runtime.store(case.subject)
            store.audit(case.op, runtime.registry())
            assert case.state() == finished
            with patch('cj_cleanup.store.all_confirmed', return_value=False):
                store.audit(case.op, runtime.registry())
            mislabelled = case.state()
            assert mislabelled == (True,) + finished[1:]
            for raw, expected in ((original, 'complete'), (version_only, 'complete'), (described, 'complete'),
                                  (unsafe, 'blocked'), (added, 'blocked')):
                registry.write_bytes(raw)
                assert case.progress() == 'complete'
                assert case.proof(reader) == expected
                assert case.proof_off(reader) == 'blocked'
                assert case.state() == mislabelled
            registry.write_bytes(version_only)
            other = 2 if reader == 1 else 1
            case.proof(other, status=403)

            # The bit is disregarded only with all original evidence present.
            with psycopg.connect(**config) as audit:
                saved = audit.execute('SELECT r.subject_digest,r.operation_id,r.invocation_id,r.request_digest,r.receipt_bytes '
                                      'FROM cj_cleanup_domain_result r JOIN cj_cleanup_step s '
                                      'ON (s.subject_digest,s.operation_id,s.invocation_id)=(r.subject_digest,r.operation_id,r.invocation_id) '
                                      'WHERE s.operation_id=%s AND s.target=%s', (case.op, FEEDBACK)).fetchone()
                audit.execute('DELETE FROM cj_cleanup_domain_result WHERE operation_id=%s AND invocation_id=%s',
                              (case.op, saved[2]))
            assert case.proof(reader) == 'unknown'
            with psycopg.connect(**config) as audit:
                audit.execute('INSERT INTO cj_cleanup_domain_result VALUES(%s,%s,%s,%s,%s)', saved)
            assert case.proof(reader) == 'complete'
            metadata = GatewayStore(store)
            metadata.record_gate(case.op, 'original_usage_outcome_unresolved')
            assert case.proof(reader) == 'unknown'
            metadata.record_gate(case.op, None)
            assert case.proof(reader) == 'complete' and case.state() == mislabelled
            print('PASS #3031 V{}/V{}: historical mislabel reads complete only with full original evidence; bit unchanged'.format(
                device_version, reader))

            # 3. An unfinished operation is never treated as a mislabel.
            live = confirmed('history-v{}-live'.format(device_version), device_version)
            with psycopg.connect(**config) as audit:
                audit.execute('UPDATE cj_cleanup_operation SET blocked=true WHERE operation_id=%s', (live.op,))
            stuck = live.state()
            for raw in (original, described):
                registry.write_bytes(raw)
                assert live.progress() == live.proof(reader) == live.proof_off(reader) == 'blocked'
                with pytest.raises(Denied):
                    gateway.resume(live.subject, live.op)
                assert live.state() == stuck

            # 4. A blocked operation still stops its tasks and records the gate, and dispatches nothing.
            stopped = confirmed('history-v{}-stopped'.format(device_version), device_version)
            registry.write_bytes(unsafe)
            resolve, calls, answer = gateway.resolve_original, [], [False]

            def stop(operation):
                calls.append(operation)
                return answer[0]

            gates = GatewayStore(runtime.store(stopped.subject))

            def gate():
                return gates.snapshot(stopped.op)[3]

            gateway.resolve_original = lambda subject, operation: replace(resolve(subject, operation), stop_tasks=stop)
            executions.clear()
            try:
                with patch.object(MetadataHook, 'execute', count), \
                     patch.object(DeviceHook, 'reconcile', side_effect=AssertionError('unsafe reconcile')):
                    assert gateway.resume(stopped.subject, stopped.op)['online_status'] == 'blocked'
                    assert calls == [stopped.op] and gate() == 'original_tasks_not_yet_stopped'
                    answer[0] = True
                    with pytest.raises(Denied):
                        gateway.resume(stopped.subject, stopped.op)
                    assert calls == [stopped.op] * 2 and gate() is None
            finally:
                gateway.resolve_original = resolve
            assert executions == [] and stopped.state()[0] is True
            registry.write_bytes(original)
            assert stopped.progress() == stopped.proof(reader) == 'blocked'
            print('PASS #3051 V{}/V{}: unfinished blocked stays blocked; task stop and gate still run, no dispatch'.format(
                device_version, reader))
