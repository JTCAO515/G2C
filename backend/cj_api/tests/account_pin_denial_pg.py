"""#3031, #3117 review P2-4. Switch on: a missing fence or an inconsistent original digest denies progress.

Same private restricted PG as account_pin_pg. Also: a 403 that follows a persisted device report
is no authority for a new dispatch. Component inventory only.
"""
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import psycopg

from cj_api.local_app import create_local_app
from cj_api.local_cleanup import Configuration
from cj_cleanup.core import digest, encode
from cj_cleanup.metadata_hook import MetadataHook

import dev_auth


DEVICE = 'device-cache/sdk-session-keychain'
INVENTORY = ('business/feedback-private-actions', DEVICE, 'business/cleanup-metadata')


def exercise_denial(root, path):
    auth = root / 'denial-auth'
    dev_auth.init(auth, ['denial'])
    token = dev_auth.token(auth, 'denial', 30)
    config = json.loads(path.read_bytes())
    catalog = json.loads((Path(__file__).resolve().parents[2] / 'storage-registry.json').read_bytes())
    controls = next(s for s in catalog['stores'] if s['id'] == 'cleanup-control')
    registry = root / 'denial-registry.json'
    document = dict(version='denial-original', stores=[
        dict(id='device-cache', objects=[dict(id='sdk-session-keychain', cleanup_protocol='CLEANUP@1.1')]),
        dict(id='business', objects=[dict(id=k.split('/')[1], cleanup_protocol='CLEANUP@1.1')
                                     for k in (INVENTORY[0], INVENTORY[2])]), controls])
    original = encode(document)
    document['stores'][0]['objects'][0]['retention'] = 'revised description'
    described = encode(document)
    registry.write_bytes(original)
    options = Configuration({'denial': b'synthetic-private-denial-key-001'}, 'denial', 3600, INVENTORY, registry,
                            control_records=True, pin_descriptive_drift='on')

    with TestClient(create_local_app(conninfo_path=path, auth_dir=auth, cleanup_configuration=options)) as client:
        def post(url, value, scheme='Bearer', credential=token, status=200):
            response = client.post(url, content=encode(value), headers={
                'Authorization': scheme + ' ' + credential, 'Content-Type': 'application/octet-stream'})
            assert response.status_code == status, (response.status_code, response.text)
            return response.json()

        device = post('/v4/cleanup-devices', dict(version='CLEANUP-DEVICE@4', action_id='register',
                                                  device_id='device-denial', state_ref=digest(b'denial')))
        prepared = post('/v1/account-cleanup-operations', dict(version='CLEANUP-API@1', action_id='prepare',
                                                               binding_id=device['binding_id']))
        op = prepared['operation_id']
        url = '/v1/account-cleanup-operations/' + op
        result = post(url + '/confirmation', dict(version='CLEANUP-API@1', registry_digest=prepared['registry_digest'],
                                                  confirmation='DELETE_ACCOUNT'))
        assert result['online_status'] == 'unknown' and result['business_access'] == 'revoked'
        call = post('/v4/cleanup-device-calls', dict(version='CLEANUP-DEVICE@4', action_id='call',
                    binding_id=device['binding_id'], reason='session_invalid'), 'Device', device['device_token'])['invocation']
        receipt = dict(version='CLEANUP-DEVICE@4', action_id='report', operation_id=op,
                       invocation_id=call['call']['invocation_id'], binding_id=device['binding_id'],
                       request_digest=call['request_digest'], outcome='confirmed')
        registry.write_bytes(described)

        def admin(statement, values):
            with psycopg.connect(**config) as connection:
                connection.execute('SET session_replication_role = replica')
                cursor = connection.execute(statement, values)
                return cursor.fetchall() if cursor.description else cursor.rowcount

        def state():
            return (admin('SELECT xmin::text,blocked FROM cj_cleanup_operation WHERE operation_id=%s', (op,)),
                    admin('SELECT xmin::text,t::text FROM cj_cleanup_step t WHERE operation_id=%s ORDER BY target', (op,)),
                    admin('SELECT t::text FROM cj_cleanup_domain_result t WHERE operation_id=%s ORDER BY invocation_id', (op,)))

        def progress(status):
            response = client.get(url, headers={'Authorization': 'Cleanup ' + prepared['progress_token']})
            assert response.status_code == status, (response.status_code, response.text)
            return response.json()

        executions = []
        execute = MetadataHook.execute

        def count(hook, request):
            executions.append(request.target)
            return execute(hook, request)

        assert progress(200)['online_status'] == 'unknown'
        before = state()
        with patch.object(MetadataHook, 'execute', count):
            # 1. No fence row for the original: denied, nothing written, nothing dispatched.
            fence = admin('SELECT subject_digest,operation_id FROM cj_account_fence WHERE operation_id=%s', (op,))
            assert len(fence) == 1
            saved = admin('SELECT to_jsonb(t)::text FROM cj_account_fence t WHERE operation_id=%s', (op,))[0][0]
            assert admin('DELETE FROM cj_account_fence WHERE operation_id=%s', (op,)) == 1
            progress(403)
            assert state() == before and executions == []
            assert admin('INSERT INTO cj_account_fence SELECT * FROM jsonb_populate_record(NULL::cj_account_fence,%s::jsonb)',
                         (saved,)) == 1
            assert progress(200)['online_status'] == 'unknown'

            # 2. The stored confirmation digest no longer matches the original request: denied.
            confirmed = admin('SELECT confirmation_digest FROM cj_cleanup_operation WHERE operation_id=%s', (op,))[0][0]
            assert admin('UPDATE cj_cleanup_operation SET confirmation_digest=%s WHERE operation_id=%s',
                         (digest(b'inconsistent'), op)) == 1
            inconsistent = state()
            progress(403)
            assert state() == inconsistent and executions == []
            print('PASS #3031 pinned progress denies a missing fence and an inconsistent digest, no write, no dispatch')

            # 3. The report is persisted before the continuation is denied. The 403 dispatches nothing.
            reports = admin('SELECT count(*) FROM cj_cleanup_device_call WHERE state=\'confirmed\'', ())
            post('/v4/cleanup-device-receipts', receipt, 'Cleanup', call['receipt_token'], 403)
            persisted = admin('SELECT count(*) FROM cj_cleanup_device_call WHERE state=\'confirmed\'', ())
            assert persisted[0][0] == reports[0][0] + 1
            assert state() == inconsistent and executions == []
            post('/v4/cleanup-device-receipts', receipt, 'Cleanup', call['receipt_token'], 403)
            progress(403)
            assert state() == inconsistent and executions == []

            # 4. With the original evidence back, the same report continues the original once.
            assert admin('UPDATE cj_cleanup_operation SET confirmation_digest=%s WHERE operation_id=%s',
                         (confirmed, op)) == 1
            assert executions == []
            assert post('/v4/cleanup-device-receipts', receipt, 'Cleanup', call['receipt_token'])['state'] == 'confirmed'
            assert executions == [INVENTORY[2]]
            assert progress(200)['online_status'] == 'complete'
        print('PASS #3031 a 403 after report persistence is no dispatch authority; restored original dispatches once')
