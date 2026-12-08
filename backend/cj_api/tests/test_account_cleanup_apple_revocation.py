"""#2408 CLEANUP-API@1.1: the confirmation may carry an Apple authorization code; the route hands it on only after a
confirmed deletion, never changes the response for it, and parses @1 exactly as before. A @1.1 confirmation binds the
canonical @1 bytes, never the code (L2 12-08: the App cannot keep the code across a crash). Fake gateway, no database."""
import json
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import pytest

from cj_api.account_cleanup_routes import APPLE_CODE, register_account_cleanup_routes
from cj_auth.apple_revocation import CODE as WORKER_CODE
from cj_cleanup.core import Conflict, digest
from cj_strict_json import compact

OPERATION = 'op-' + 'a' * 20
REGISTRY = 'b' * 64
CODE = 'c0123456789abcdef.0.rxyz.synthetic'


class Gateway:
    def __init__(self, phase='confirmed', error=None):
        self.phase, self.error, self.calls = phase, error, []

    def confirm(self, token, operation_id, registry_digest, confirmation, input_digest, project):
        self.calls.append((token, operation_id, registry_digest, confirmation, input_digest))
        if self.error:
            raise self.error
        return project(dict(version='CLEANUP-API@1', operation_id=operation_id, phase=self.phase,
                            status='blocked' if self.phase == 'prepared' else 'running'))


def api(gateway, revocation):
    app = FastAPI()

    @app.middleware('http')
    async def request_id(request: Request, call_next):
        request.state.request_id = str(uuid4())
        return await call_next(request)
    register_account_cleanup_routes(app, gateway, apple_revocation=revocation)
    return TestClient(app)


def confirm(client, body, raw=None):
    raw = json.dumps(body).encode() if raw is None else raw
    return raw, client.post(f'/v1/account-cleanup-operations/{OPERATION}/confirmation', content=raw,
                            headers={'Authorization': 'Bearer t0k3n', 'Content-Type': 'application/octet-stream'})


V1 = dict(version='CLEANUP-API@1', registry_digest=REGISTRY, confirmation='DELETE_ACCOUNT')
V11 = dict(V1, version='CLEANUP-API@1.1', apple_authorization_code=CODE)
CANONICAL_V1 = b'{"confirmation":"DELETE_ACCOUNT","registry_digest":"' + REGISTRY.encode() + b'","version":"CLEANUP-API@1"}'


def test_a_confirmed_v11_deletion_hands_the_code_on_and_answers_as_v1():
    handed, gateway = [], Gateway()
    client = api(gateway, handed.append)
    raw, response = confirm(client, V11)
    assert response.status_code == 200 and response.json()['phase'] == 'confirmed'
    assert response.json()['version'] == 'CLEANUP-API@1'
    assert handed == [CODE]
    # The canonical @1 bytes of the same confirmation, never the bytes with the code.
    assert gateway.calls == [('t0k3n', OPERATION, REGISTRY, 'DELETE_ACCOUNT', digest(CANONICAL_V1))]
    assert digest(raw) != digest(CANONICAL_V1)
    assert CODE not in response.text


def test_v1_is_unchanged_and_hands_nothing_on():
    handed, gateway = [], Gateway()
    raw, response = confirm(api(gateway, handed.append), V1)
    assert response.status_code == 200 and handed == [] and gateway.calls[0][4] == digest(raw)


def test_a_new_code_or_the_canonical_v1_bytes_are_the_same_confirmation():
    """After a crash the App holds no code: it resends the canonical @1 bytes from its journal, or asks Apple again."""
    assert CANONICAL_V1 == compact(V1, sort_keys=True)
    gateway = Gateway()
    client = api(gateway, None)
    confirm(client, V11)
    confirm(client, dict(V11, apple_authorization_code='another0123456789.fresh'))
    confirm(client, None, raw=json.dumps(V11, indent=2).encode())  # the code request's own layout does not matter
    confirm(client, None, raw=CANONICAL_V1)
    assert {call[4] for call in gateway.calls} == {digest(CANONICAL_V1)} and len(gateway.calls) == 4
    # @1 still binds its exact bytes: any other layout of @1 is a different confirmation (refused as a conflict).
    confirm(client, V1)
    assert gateway.calls[-1][4] == digest(json.dumps(V1).encode()) != digest(CANONICAL_V1)


@pytest.mark.parametrize('gateway,status', [(Gateway(phase='prepared'), 200), (Gateway(error=Conflict('x')), 409),
                                            (Gateway(error=RuntimeError('x')), 503)])
def test_no_revocation_unless_the_deletion_is_confirmed(gateway, status):
    handed = []
    _, response = confirm(api(gateway, handed.append), V11)
    assert response.status_code == status and handed == []


def test_a_failing_hand_off_never_changes_the_deletion():
    def broken(code):
        raise OSError('signer down')
    _, response = confirm(api(Gateway(), broken), V11)
    assert response.status_code == 200 and response.json()['phase'] == 'confirmed'


def test_without_a_revocation_hook_v11_still_deletes():
    _, response = confirm(api(Gateway(), None), V11)
    assert response.status_code == 200


@pytest.mark.parametrize('body', [
    dict(V11, apple_authorization_code='short'), dict(V11, apple_authorization_code='a b' * 10),
    dict(V11, apple_authorization_code=12345678901234567), dict(V11, apple_authorization_code=None),
    dict(V11, apple_authorization_code='x' * 1025), dict(V1, apple_authorization_code=CODE),
    {k: v for k, v in V11.items() if k != 'apple_authorization_code'}, dict(V11, version='CLEANUP-API@2'),
    dict(V11, extra=1), dict(V1, version=['CLEANUP-API@1'])])
def test_shapes_outside_v1_and_v11_are_refused_before_the_gateway(body):
    handed, gateway = [], Gateway()
    _, response = confirm(api(gateway, handed.append), body)
    assert response.status_code == 400 and response.json()['error']['code'] == 'INVALID_CLEANUP_INPUT'
    assert gateway.calls == [] and handed == []


def test_other_cleanup_requests_still_take_only_v1():
    class Prepare(Gateway):
        def prepare(self, *args):
            raise AssertionError('not reached')
    raw = json.dumps(dict(version='CLEANUP-API@1.1', action_id='a' * 22, binding_id='b' * 22)).encode()
    response = api(Prepare(), None).post('/v1/account-cleanup-operations', content=raw,
                                         headers={'Authorization': 'Bearer t0k3n', 'Content-Type': 'application/octet-stream'})
    assert response.status_code == 400


def test_the_api_and_the_worker_accept_the_same_code_grammar():
    """A code the API takes but the worker refuses would be dropped without a trace."""
    assert APPLE_CODE.pattern == WORKER_CODE.pattern and APPLE_CODE.flags == WORKER_CODE.flags
